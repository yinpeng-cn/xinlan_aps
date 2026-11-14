from collections.abc import Sequence
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.tenant.model import TenantModel
from app.core.exceptions import CustomException
from app.plugin.module_xinlan.customer.model import CustomerModel
from app.plugin.module_xinlan.production_batch.model import ProductionOrderModel

from .model import SalesOrderLineModel, SalesOrderModel
from .schema import (
    MarketingSplitLineSchema,
    MarketingSplitResultSchema,
    SalesOrderCreateSchema,
    SalesOrderLineCreateSchema,
    SalesOrderLineUpdateSchema,
    SalesOrderUpdateSchema,
)


class SalesOrderCRUD:
    """订单主表和订单明细的数据访问层。"""

    @staticmethod
    async def _tenant_name(session: AsyncSession, tenant_id: str) -> str:
        """从租户表读取名称，避免前端伪造租户名称。"""
        try:
            tenant_pk = int(tenant_id)
        except (TypeError, ValueError) as exc:
            raise CustomException(msg="租户编号无效", status_code=400) from exc
        name = await session.scalar(
            select(TenantModel.name).where(TenantModel.id == tenant_pk)
        )
        if not name:
            raise CustomException(msg="当前租户不存在", status_code=400)
        return name

    @staticmethod
    async def _check_customer(
        session: AsyncSession,
        tenant_id: str,
        customer_id: int,
    ) -> None:
        """订单只能绑定当前租户下的客户。"""
        exists = await session.scalar(
            select(CustomerModel.id).where(
                CustomerModel.id == customer_id,
                CustomerModel.tenant_id == tenant_id,
            )
        )
        if exists is None:
            raise CustomException(msg="客户不存在或不属于当前租户", status_code=400)

    @staticmethod
    async def get_list(
        session: AsyncSession,
        tenant_id: str,
        sales_order_no: str | None = None,
        customer_id: int | None = None,
        status: str | None = None,
    ) -> Sequence[SalesOrderModel]:
        """按当前租户查询订单列表。"""
        statement = select(SalesOrderModel).where(
            SalesOrderModel.tenant_id == tenant_id
        )
        if sales_order_no:
            statement = statement.where(
                SalesOrderModel.sales_order_no.ilike(f"%{sales_order_no.strip()}%")
            )
        if customer_id is not None:
            statement = statement.where(SalesOrderModel.customer_id == customer_id)
        if status:
            statement = statement.where(SalesOrderModel.status == status.strip())
        else:
            # 取消订单保留在数据库用于审计，但不应混入默认业务工作台。
            # 传入 status=CANCELLED 时仍可查询历史记录。
            statement = statement.where(SalesOrderModel.status != "CANCELLED")
        statement = statement.order_by(
            SalesOrderModel.promised_date,
            SalesOrderModel.priority_level.desc(),
            SalesOrderModel.id,
        )
        result = await session.scalars(statement)
        return result.all()

    @staticmethod
    async def get_by_id(
        session: AsyncSession,
        tenant_id: str,
        order_id: int,
    ) -> SalesOrderModel | None:
        return await session.scalar(
            select(SalesOrderModel).where(
                SalesOrderModel.id == order_id,
                SalesOrderModel.tenant_id == tenant_id,
            )
        )

    @staticmethod
    async def get_lines(
        session: AsyncSession,
        tenant_id: str,
        order_id: int,
    ) -> Sequence[SalesOrderLineModel]:
        result = await session.scalars(
            select(SalesOrderLineModel)
            .where(
                SalesOrderLineModel.tenant_id == tenant_id,
                SalesOrderLineModel.sales_order_id == order_id,
            )
            .order_by(SalesOrderLineModel.line_no, SalesOrderLineModel.id)
        )
        return result.all()

    @staticmethod
    async def get_active_line_count(
        session: AsyncSession,
        tenant_id: str,
        order_id: int,
    ) -> int:
        """统计未取消的订单明细，供订单列表显示。"""
        count = await session.scalar(
            select(func.count(SalesOrderLineModel.id)).where(
                SalesOrderLineModel.tenant_id == tenant_id,
                SalesOrderLineModel.sales_order_id == order_id,
                SalesOrderLineModel.status != "CANCELLED",
            )
        )
        return int(count or 0)

    @staticmethod
    async def create(
        session: AsyncSession,
        tenant_id: str,
        data: SalesOrderCreateSchema,
    ) -> SalesOrderModel:
        """创建订单主表和明细。"""
        tenant_name = await SalesOrderCRUD._tenant_name(session, tenant_id)
        await SalesOrderCRUD._check_customer(session, tenant_id, data.customer_id)
        duplicate = await session.scalar(
            select(SalesOrderModel.id).where(
                SalesOrderModel.tenant_id == tenant_id,
                SalesOrderModel.sales_order_no == data.sales_order_no.strip(),
            )
        )
        if duplicate is not None:
            raise CustomException(msg="订单号已存在", status_code=400)

        line_numbers = [line.line_no for line in data.lines]
        if len(line_numbers) != len(set(line_numbers)):
            raise CustomException(msg="订单明细序号不能重复", status_code=400)

        now = datetime.now(timezone.utc)
        order = SalesOrderModel(
            # sales_order_no 单独做 strip 处理，避免从 model_dump 中重复传入。
            **data.model_dump(exclude={"lines", "sales_order_no"}),
            sales_order_no=data.sales_order_no.strip(),
            tenant_id=tenant_id,
            tenant_name=tenant_name,
            created_time=now,
            updated_time=now,
            version=1,
        )
        session.add(order)
        await session.flush()

        for line_data in data.lines:
            session.add(
                SalesOrderLineModel(
                    **line_data.model_dump(),
                    tenant_id=tenant_id,
                    tenant_name=tenant_name,
                    sales_order_id=order.id,
                    created_time=now,
                    updated_time=now,
                    version=1,
                )
            )
        await session.flush()
        await session.refresh(order)
        return order

    @staticmethod
    async def update(
        session: AsyncSession,
        tenant_id: str,
        order_id: int,
        data: SalesOrderUpdateSchema,
    ) -> SalesOrderModel | None:
        order = await SalesOrderCRUD.get_by_id(session, tenant_id, order_id)
        if order is None:
            return None

        values = data.model_dump(exclude_unset=True, exclude_none=True)
        if 'promised_at' in data.model_fields_set or 'promised_date' in values:
            values['promised_at'] = data.promised_at
        if "customer_id" in values:
            await SalesOrderCRUD._check_customer(session, tenant_id, values["customer_id"])
        if "sales_order_no" in values:
            duplicate = await session.scalar(
                select(SalesOrderModel.id).where(
                    SalesOrderModel.tenant_id == tenant_id,
                    SalesOrderModel.sales_order_no == values["sales_order_no"].strip(),
                    SalesOrderModel.id != order_id,
                )
            )
            if duplicate is not None:
                raise CustomException(msg="订单号已存在", status_code=400)
            values["sales_order_no"] = values["sales_order_no"].strip()

        for field_name, field_value in values.items():
            setattr(order, field_name, field_value)
        order.updated_time = datetime.now(timezone.utc)
        order.version = (order.version or 0) + 1
        await session.flush()
        await session.refresh(order)
        return order

    @staticmethod
    async def deactivate(
        session: AsyncSession,
        tenant_id: str,
        order_id: int,
    ) -> SalesOrderModel | None:
        order = await SalesOrderCRUD.get_by_id(session, tenant_id, order_id)
        if order is None:
            return None
        order.status = "CANCELLED"
        order.updated_time = datetime.now(timezone.utc)
        order.version = (order.version or 0) + 1
        await session.flush()
        await session.refresh(order)
        return order

    @staticmethod
    async def create_line(
        session: AsyncSession,
        tenant_id: str,
        order_id: int,
        data: SalesOrderLineCreateSchema,
    ) -> SalesOrderLineModel:
        order = await SalesOrderCRUD.get_by_id(session, tenant_id, order_id)
        if order is None:
            raise CustomException(msg="订单不存在", status_code=404)
        duplicate = await session.scalar(
            select(SalesOrderLineModel.id).where(
                SalesOrderLineModel.tenant_id == tenant_id,
                SalesOrderLineModel.sales_order_id == order_id,
                SalesOrderLineModel.line_no == data.line_no,
            )
        )
        if duplicate is not None:
            raise CustomException(msg="明细序号已存在", status_code=400)
        now = datetime.now(timezone.utc)
        line = SalesOrderLineModel(
            **data.model_dump(),
            tenant_id=tenant_id,
            tenant_name=order.tenant_name,
            sales_order_id=order_id,
            created_time=now,
            updated_time=now,
            version=1,
        )
        session.add(line)
        await session.flush()
        await session.refresh(line)
        return line

    @staticmethod
    async def get_line_by_id(
        session: AsyncSession,
        tenant_id: str,
        order_id: int,
        line_id: int,
    ) -> SalesOrderLineModel | None:
        return await session.scalar(
            select(SalesOrderLineModel).where(
                SalesOrderLineModel.id == line_id,
                SalesOrderLineModel.sales_order_id == order_id,
                SalesOrderLineModel.tenant_id == tenant_id,
            )
        )

    @staticmethod
    async def update_line(
        session: AsyncSession,
        tenant_id: str,
        order_id: int,
        line_id: int,
        data: SalesOrderLineUpdateSchema,
    ) -> SalesOrderLineModel | None:
        line = await SalesOrderCRUD.get_line_by_id(
            session, tenant_id, order_id, line_id
        )
        if line is None:
            return None
        values = data.model_dump(exclude_unset=True, exclude_none=True)
        if "line_no" in values:
            duplicate = await session.scalar(
                select(SalesOrderLineModel.id).where(
                    SalesOrderLineModel.tenant_id == tenant_id,
                    SalesOrderLineModel.sales_order_id == order_id,
                    SalesOrderLineModel.line_no == values["line_no"],
                    SalesOrderLineModel.id != line_id,
                )
            )
            if duplicate is not None:
                raise CustomException(msg="明细序号已存在", status_code=400)
        for field_name, field_value in values.items():
            setattr(line, field_name, field_value)
        line.updated_time = datetime.now(timezone.utc)
        line.version = (line.version or 0) + 1
        await session.flush()
        await session.refresh(line)
        return line

    @staticmethod
    async def deactivate_line(
        session: AsyncSession,
        tenant_id: str,
        order_id: int,
        line_id: int,
    ) -> SalesOrderLineModel | None:
        line = await SalesOrderCRUD.get_line_by_id(
            session, tenant_id, order_id, line_id
        )
        if line is None:
            return None
        line.status = "CANCELLED"
        line.updated_time = datetime.now(timezone.utc)
        line.version = (line.version or 0) + 1
        await session.flush()
        await session.refresh(line)
        return line

    # ========================================================
    # 营销智能推荐系统对接：upsert + 子表级联覆盖
    # ========================================================

    @staticmethod
    async def marketing_find_existing_order(
        session: AsyncSession,
        tenant_id: str,
        sales_order_no: str,
    ) -> SalesOrderModel | None:
        """按 (tenant_id, sales_order_no) 唯一查找本地已有订单。"""
        return await session.scalar(
            select(SalesOrderModel).where(
                SalesOrderModel.tenant_id == tenant_id,
                SalesOrderModel.sales_order_no == sales_order_no.strip(),
            )
        )

    @staticmethod
    async def marketing_count_active_batches(
        session: AsyncSession,
        tenant_id: str,
        sales_order_no: str,
    ) -> int:
        """统计该销售订单下未取消的 production_batch 数量（连查 4 表）。"""
        result = await session.execute(
            text(
                """
                SELECT COUNT(b.id)
                FROM public.xinlan_sales_order so
                JOIN public.xinlan_sales_order_line sol
                  ON sol.tenant_id = so.tenant_id AND sol.sales_order_id = so.id
                 AND sol.status <> 'CANCELLED'
                JOIN public.xinlan_production_order po
                  ON po.tenant_id = sol.tenant_id
                 AND po.sales_order_line_id = sol.id
                 AND po.status <> 'CANCELLED'
                LEFT JOIN public.xinlan_production_batch b
                  ON b.tenant_id = po.tenant_id
                 AND b.production_order_id = po.id
                 AND b.status <> 'CANCELLED'
                WHERE so.tenant_id = :tenant_id
                  AND so.sales_order_no = :order_no
                  AND so.status <> 'CANCELLED'
                """
            ),
            {"tenant_id": tenant_id, "order_no": sales_order_no.strip()},
        )
        return int(result.scalar() or 0)

    @staticmethod
    async def marketing_delete_children(
        session: AsyncSession,
        tenant_id: str,
        sales_order_id: int,
    ) -> tuple[list[int], list[int]]:
        """覆盖前删除 sales_order 下的 line + production_order + route_binding。

        返回 (deleted_line_ids, deleted_production_order_ids) 供日志记录。
        production_batch 不在此处删除：调用方应先做拦截或 force=true 时由 FK 决定行为。
        """
        # 查现有 line ids
        line_result = await session.execute(
            select(SalesOrderLineModel.id).where(
                SalesOrderLineModel.tenant_id == tenant_id,
                SalesOrderLineModel.sales_order_id == sales_order_id,
            )
        )
        line_ids = [row[0] for row in line_result.all()]
        if not line_ids:
            return ([], [])

        # 查现有 production_order ids
        po_result = await session.execute(
            select(ProductionOrderModel.id).where(
                ProductionOrderModel.tenant_id == tenant_id,
                ProductionOrderModel.sales_order_line_id.in_(line_ids),
            )
        )
        po_ids = [row[0] for row in po_result.all()]

        # 删 route_binding（如果有 po）
        if po_ids:
            await session.execute(
                text(
                    """
                    DELETE FROM public.xinlan_production_order_process_binding
                    WHERE tenant_id = :tenant_id
                      AND production_order_id = ANY(:po_ids)
                    """
                ),
                {"tenant_id": tenant_id, "po_ids": po_ids},
            )

        # 删 production_order
        if po_ids:
            await session.execute(
                text(
                    """
                    DELETE FROM public.xinlan_production_order
                    WHERE tenant_id = :tenant_id
                      AND id = ANY(:po_ids)
                    """
                ),
                {"tenant_id": tenant_id, "po_ids": po_ids},
            )

        # 删 line
        await session.execute(
            text(
                """
                DELETE FROM public.xinlan_sales_order_line
                WHERE tenant_id = :tenant_id
                  AND sales_order_id = :sales_order_id
                """
            ),
            {"tenant_id": tenant_id, "sales_order_id": sales_order_id},
        )
        await session.flush()
        return (line_ids, po_ids)

    @staticmethod
    async def marketing_upsert_order(
        session: AsyncSession,
        tenant_id: str,
        tenant_name: str,
        existing: SalesOrderModel | None,
        result: MarketingSplitResultSchema,
        user_id: int | None,
        now: datetime,
    ) -> SalesOrderModel:
        """upsert sales_order：存在则更新，不存在则插入。"""
        if existing is not None:
            existing.customer_id = result.customer_id
            existing.order_date = result.order_date
            existing.promised_date = result.promised_date
            existing.priority_level = result.priority_level
            existing.status = result.status
            existing.source_system = "MARKETING"
            existing.source_version = result.source_version
            existing.remark = result.remark
            existing.updated_time = now
            existing.updated_id = user_id
            existing.version = (existing.version or 0) + 1
            await session.flush()
            await session.refresh(existing)
            return existing

        order = SalesOrderModel(
            tenant_id=tenant_id,
            tenant_name=tenant_name,
            sales_order_no=result.sales_order_no.strip(),
            customer_id=result.customer_id,
            order_date=result.order_date,
            promised_date=result.promised_date,
            priority_level=result.priority_level,
            status=result.status,
            source_system="MARKETING",
            source_version=result.source_version,
            remark=result.remark,
            created_time=now,
            updated_time=now,
            created_id=user_id,
            updated_id=user_id,
            version=1,
        )
        session.add(order)
        await session.flush()
        await session.refresh(order)
        return order

    @staticmethod
    async def marketing_insert_lines(
        session: AsyncSession,
        tenant_id: str,
        tenant_name: str,
        sales_order_id: int,
        lines: list[MarketingSplitLineSchema],
        user_id: int | None,
        now: datetime,
    ) -> dict[int, int]:
        """插入 line，返回 line_no -> line_id 映射。"""
        line_no_to_id: dict[int, int] = {}
        for line_data in lines:
            line = SalesOrderLineModel(
                tenant_id=tenant_id,
                tenant_name=tenant_name,
                sales_order_id=sales_order_id,
                line_no=line_data.line_no,
                product_id=line_data.product_id,
                color_code=line_data.color_code,
                quantity=line_data.quantity,
                quantity_unit=line_data.quantity_unit,
                status=line_data.status,
                created_time=now,
                updated_time=now,
                created_id=user_id,
                updated_id=user_id,
                version=1,
            )
            session.add(line)
            await session.flush()
            await session.refresh(line)
            line_no_to_id[line_data.line_no] = line.id
        return line_no_to_id

    @staticmethod
    async def marketing_insert_production_orders(
        session: AsyncSession,
        tenant_id: str,
        tenant_name: str,
        line_no_to_id: dict[int, int],
        lines: list[MarketingSplitLineSchema],
        user_id: int | None,
        now: datetime,
    ) -> tuple[dict[tuple[int, str], int], int]:
        """插入 production_order，返回 ((line_no, po_no) -> po_id) 映射 + 总数。

        插入前检查 (tenant_id, production_order_no) 是否已被其他销售订单占用。
        """
        po_id_map: dict[tuple[int, str], int] = {}
        total = 0
        for line_data in lines:
            line_id = line_no_to_id[line_data.line_no]
            for po_data in line_data.production_orders:
                # 检查 production_order_no 是否跨订单冲突
                existing_po = await session.scalar(
                    select(ProductionOrderModel.id).where(
                        ProductionOrderModel.tenant_id == tenant_id,
                        ProductionOrderModel.production_order_no
                        == po_data.production_order_no.strip(),
                    )
                )
                if existing_po is not None:
                    raise CustomException(
                        msg=(
                            f"生产订单号 {po_data.production_order_no} 已被"
                            "其他销售订单占用，无法导入"
                        ),
                        status_code=409,
                    )
                po = ProductionOrderModel(
                    tenant_id=tenant_id,
                    tenant_name=tenant_name,
                    production_order_no=po_data.production_order_no.strip(),
                    sales_order_line_id=line_id,
                    quantity=po_data.quantity,
                    quantity_unit=po_data.quantity_unit,
                    status=po_data.status,
                    confirmed_by=None,
                    confirmed_at=None,
                    created_time=now,
                    updated_time=now,
                    created_id=user_id,
                    updated_id=user_id,
                    version=1,
                )
                session.add(po)
                await session.flush()
                await session.refresh(po)
                po_id_map[(line_data.line_no, po_data.production_order_no)] = po.id
                total += 1
        return (po_id_map, total)

    @staticmethod
    async def marketing_upsert_route_bindings(
        session: AsyncSession,
        tenant_id: str,
        tenant_name: str,
        line_no_to_id: dict[int, int],
        po_id_map: dict[tuple[int, str], int],
        lines: list[MarketingSplitLineSchema],
        user_id: int | None,
        user_name: str | None,
        now: datetime,
    ) -> int:
        """对每条带 route_id 的 line，把该 line 下第一个 production_order 绑定到路线。

        简化策略：line 的 route 信息绑定到该 line 的第一个 production_order；
        若需要绑定到所有 production_order，可调整此方法。
        """
        bound = 0
        for line_data in lines:
            if not line_data.route_id:
                continue
            if not line_data.production_orders:
                continue
            first_po_no = line_data.production_orders[0].production_order_no
            po_id = po_id_map.get((line_data.line_no, first_po_no))
            if po_id is None:
                continue
            # 旧绑定（如有）标为 SUPERSEDED
            await session.execute(
                text(
                    """
                    UPDATE public.xinlan_production_order_process_binding
                    SET status = 'SUPERSEDED', updated_time = :now
                    WHERE tenant_id = :tenant_id
                      AND production_order_id = :po_id
                      AND status = 'ACTIVE'
                    """
                ),
                {"tenant_id": tenant_id, "po_id": po_id, "now": now},
            )
            # 插入新绑定
            await session.execute(
                text(
                    """
                    INSERT INTO public.xinlan_production_order_process_binding
                      (tenant_id, tenant_name, production_order_id, route_id,
                       route_version, technical_owner_name, status, bound_at,
                       created_time, updated_time, created_id, updated_id, version)
                    VALUES
                      (:tenant_id, :tenant_name, :po_id, :route_id,
                       :route_version, :technical_owner_name, 'ACTIVE', :now,
                       :now, :now, :user_id, :user_id, 1)
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "tenant_name": tenant_name,
                    "po_id": po_id,
                    "route_id": line_data.route_id,
                    "route_version": line_data.route_version,
                    # 工艺绑定负责人取实际执行本次导入/绑定操作的登录用户姓名。
                    # 保留请求值仅作为旧客户端兼容回退，避免空姓名写入 NOT NULL 字段。
                    "technical_owner_name": (
                        (user_name or "").strip()
                        or (line_data.technical_owner_name or "").strip()
                        or "待技术部登记"
                    ),
                    "now": now,
                    "user_id": user_id,
                },
            )
            bound += 1
        await session.flush()
        return bound
