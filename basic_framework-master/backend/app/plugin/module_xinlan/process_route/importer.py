from collections.abc import Sequence
from datetime import datetime, timezone

from sqlalchemy import delete, select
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
            )
        )

        if existing_route is None:
            existing_route = ProcessRouteModel(
                tenant_id=tenant_id,
                tenant_name=tenant_name,
                route_code=route_code,
                route_version=route_version,
                product_id=route.product_id,
                effective_from=route.effective_from,
                effective_to=route.effective_to,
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
            # 同路线同版本再次导入时，更新主表并替换其步骤。
            existing_route.product_id = route.product_id
            existing_route.effective_from = route.effective_from
            existing_route.effective_to = route.effective_to
            existing_route.status = route.status
            existing_route.source_system = route.source_system
            existing_route.source_version = route.source_version
            existing_route.updated_time = now
            existing_route.version = (existing_route.version or 0) + 1
            await session.execute(
                delete(ProcessOperationModel).where(
                    ProcessOperationModel.tenant_id == tenant_id,
                    ProcessOperationModel.route_id == existing_route.id,
                )
            )

        for operation_data, operation_model in zip(
            route.operations,
            operation_models,
            strict=True,
        ):
            session.add(
                ProcessOperationModel(
                    tenant_id=tenant_id,
                    tenant_name=tenant_name,
                    route_id=existing_route.id,
                    operation_id=operation_model.id,
                    seq_no=operation_data.seq_no,
                    duration_mode=operation_data.duration_mode,
                    standard_qty=operation_data.standard_qty,
                    quantity_unit=operation_data.quantity_unit,
                    standard_minutes=operation_data.standard_minutes,
                    setup_minutes=operation_data.setup_minutes,
                    changeover_minutes=operation_data.changeover_minutes,
                    min_transfer_minutes=operation_data.min_transfer_minutes,
                    resource_type=operation_data.resource_type,
                    can_outsource=operation_data.can_outsource,
                    outsource_lead_minutes=operation_data.outsource_lead_minutes,
                    status="ACTIVE",
                    created_time=now,
                    updated_time=now,
                    version=1,
                )
            )
            operation_count += 1

    await session.flush()
    return imported_count, operation_count
