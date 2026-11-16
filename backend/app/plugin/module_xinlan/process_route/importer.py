from collections.abc import Sequence
from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.tenant.model import TenantModel
from app.core.exceptions import CustomException

from .import_schema import ProcessRouteImportItem
from .model import OperationModel, ProcessOperationModel, ProcessRouteModel


async def import_process_routes(
    session: AsyncSession,
    tenant_id: str,
    routes: Sequence[ProcessRouteImportItem],
) -> tuple[int, int]:
    """
    导入工艺路线和步骤。

    所有校验和写入都在当前数据库事务内完成。
    中途出现错误时，由 db_getter 统一回滚整次导入。
    """
    try:
        tenant_primary_key = int(tenant_id)
    except (TypeError, ValueError) as exc:
        raise CustomException(msg="当前租户编号无效", status_code=400) from exc

    tenant_name = await session.scalar(
        select(TenantModel.name).where(TenantModel.id == tenant_primary_key)
    )
    if not tenant_name:
        raise CustomException(msg="当前登录用户所属租户不存在", status_code=400)

    # 先校验整份文件中的路线主键，避免写入一半才发现重复。
    route_keys = [
        (item.route_code.strip(), item.route_version.strip()) for item in routes
    ]
    if len(route_keys) != len(set(route_keys)):
        raise CustomException(msg="导入文件中存在重复的路线编码和版本", status_code=400)

    imported_count = 0
    operation_count = 0

    for route in routes:
        sequence_numbers = [item.seq_no for item in route.operations]
        if len(sequence_numbers) != len(set(sequence_numbers)):
            raise CustomException(
                msg=f"路线 {route.route_code} 的工序顺序重复",
                status_code=400,
            )

        # 工序只能引用当前租户已有的有效工序字典。
        operation_models: list[OperationModel] = []
        for operation in route.operations:
            operation_model = await session.scalar(
                select(OperationModel).where(
                    OperationModel.tenant_id == tenant_id,
                    OperationModel.operation_code == operation.operation_code.strip(),
                    OperationModel.status == "ACTIVE",
                )
            )
            if operation_model is None:
                raise CustomException(
                    msg=f"工序编码不存在或已停用：{operation.operation_code}",
                    status_code=400,
                )
            operation_models.append(operation_model)

        now = datetime.now(timezone.utc)
        route_code = route.route_code.strip()
        route_version = route.route_version.strip()
        existing_route = await session.scalar(
            select(ProcessRouteModel).where(
                ProcessRouteModel.tenant_id == tenant_id,
                ProcessRouteModel.route_code == route_code,
                ProcessRouteModel.route_version == route_version,
            ).with_for_update()
        )

        step_rows = [] if existing_route is None else list((await session.scalars(
            select(ProcessOperationModel).where(
                ProcessOperationModel.tenant_id == tenant_id,
                ProcessOperationModel.route_id == existing_route.id,
            ).with_for_update()
        )).all())
        by_seq = {row.seq_no: row for row in step_rows}
        if len(by_seq) != len(step_rows):
            raise CustomException(msg=f"路线 {route_code} 已有重复工序顺序，需先修复", status_code=400)
        referenced = set() if existing_route is None else set((await session.execute(text('''
            SELECT DISTINCT t.process_operation_id FROM public.xinlan_schedule_task t
            JOIN public.xinlan_process_operation p ON p.id=t.process_operation_id
            WHERE t.tenant_id=:tenant AND p.tenant_id=:tenant AND p.route_id=:route
        '''), {'tenant': tenant_id, 'route': existing_route.id})).scalars().all())
        prepared = []
        for data, operation in zip(route.operations, operation_models, strict=True):
            values = data.model_dump(exclude={'operation_code'})
            for field in ('min_transfer_qty', 'max_batch_qty', 'loss_rate'):
                if field not in data.model_fields_set:
                    values.pop(field)
            values['operation_id'] = operation.id
            old = by_seq.get(data.seq_no)
            if referenced and old is None:
                raise CustomException(msg=f"路线 {route_code} 已被排产任务引用，增加工序请使用新版本", status_code=400)
            if old is not None and referenced:
                def same(a, b):
                    if isinstance(a, (float, Decimal)) and isinstance(b, (float, Decimal, int)):
                        return Decimal(str(a)) == Decimal(str(b))
                    return a == b
                if any(not same(getattr(old, key), value) for key, value in values.items()):
                    raise CustomException(msg=f"路线 {route_code} 的第 {data.seq_no} 道工序已被排产任务引用，修改请使用新版本", status_code=400)
            prepared.append((old, values))
        removed = [old for old in step_rows if old.seq_no not in sequence_numbers]
        if referenced and removed:
            raise CustomException(msg=f"路线 {route_code} 的工序已被排产任务引用，不能删除，请使用新版本", status_code=400)
        effective_from = route.effective_from
        effective_to = route.effective_to if existing_route is None or 'effective_to' in route.model_fields_set else existing_route.effective_to
        if existing_route is not None and route.source_version == 'CSV-V1' and existing_route.effective_from.astimezone(ZoneInfo('Asia/Shanghai')).date() == effective_from.astimezone(ZoneInfo('Asia/Shanghai')).date():
            # The CSV column is a date; don't erase an existing timestamp's time.
            effective_from = existing_route.effective_from
        if referenced and any((
            existing_route.product_id != route.product_id,
            existing_route.effective_from != effective_from,
            existing_route.effective_to != effective_to,
            existing_route.status != route.status,
            'specification' in route.model_fields_set and existing_route.specification != route.specification,
        )):
            raise CustomException(msg=f"路线 {route_code} 已被排产任务引用，修改请使用新版本", status_code=400)
        if referenced:
            # Unchanged recipes already in use must not be rewritten.
            operation_count += len(prepared)
            continue

        if existing_route is None:
            existing_route = ProcessRouteModel(
                tenant_id=tenant_id,
                tenant_name=tenant_name,
                route_code=route_code,
                route_version=route_version,
                product_id=route.product_id,
                effective_from=effective_from,
                specification=route.specification,
                effective_to=effective_to,
                status=route.status,
                source_system=route.source_system,
                source_version=route.source_version,
                created_time=now,
                updated_time=now,
                version=1,
            )
            session.add(existing_route)
            await session.flush()
            imported_count += 1
        else:
            # 同版本按顺序更新原步骤，保留步骤 ID 和已有排产引用。
            existing_route.product_id = route.product_id
            existing_route.effective_from = effective_from
            if 'specification' in route.model_fields_set:
                existing_route.specification = route.specification
            existing_route.effective_to = effective_to
            existing_route.status = route.status
            existing_route.source_system = route.source_system
            existing_route.source_version = route.source_version
            existing_route.updated_time = now
            existing_route.version = (existing_route.version or 0) + 1
            for old in removed:
                await session.delete(old)

        for old, values in prepared:
            if old is not None:
                for field, value in values.items():
                    setattr(old, field, value)
                old.updated_time = now
                old.version = (old.version or 0) + 1
            else:
                session.add(
                    ProcessOperationModel(
                        tenant_id=tenant_id,
                        tenant_name=tenant_name,
                        route_id=existing_route.id,
                        **values,
                        status="ACTIVE",
                        created_time=now,
                        updated_time=now,
                        version=1,
                    )
                )
            operation_count += 1

    await session.flush()
    return imported_count, operation_count
