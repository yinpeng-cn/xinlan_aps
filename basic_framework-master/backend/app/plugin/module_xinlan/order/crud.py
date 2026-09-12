from collections.abc import Sequence
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.tenant.model import TenantModel
from app.core.exceptions import CustomException
from app.plugin.module_xinlan.customer.model import CustomerModel

from .model import SalesOrderLineModel, SalesOrderModel
from .schema import (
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
