from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.plugin.module_xinlan.customer.model import CustomerModel

from .crud import SalesOrderCRUD
from .schema import (
    SalesOrderCreateSchema,
    SalesOrderLineCreateSchema,
    SalesOrderLineOutSchema,
    SalesOrderLineUpdateSchema,
    SalesOrderOutSchema,
    SalesOrderUpdateSchema,
)


class SalesOrderService:
    """订单业务层，负责组织订单主表、明细和客户名称。"""

    @staticmethod
    async def _customer_name(
        session: AsyncSession,
        tenant_id: str,
        customer_id: int,
    ) -> str | None:
        return await session.scalar(
            select(CustomerModel.customer_name).where(
                CustomerModel.id == customer_id,
                CustomerModel.tenant_id == tenant_id,
            )
        )

    @classmethod
    async def _to_dict(
        cls,
        session: AsyncSession,
        tenant_id: str,
        order,
        include_lines: bool = True,
    ) -> dict:
        data = SalesOrderOutSchema.model_validate(order).model_dump(mode="json")
        data["customer_name"] = await cls._customer_name(
            session, tenant_id, order.customer_id
        )
        # 列表和详情都返回有效明细数量；已取消明细保留历史，但不再计数。
        data["line_count"] = await SalesOrderCRUD.get_active_line_count(
            session, tenant_id, order.id
        )
        if include_lines:
            lines = await SalesOrderCRUD.get_lines(session, tenant_id, order.id)
            data["lines"] = [
                SalesOrderLineOutSchema.model_validate(line).model_dump(mode="json")
                for line in lines
            ]
        return data

    @staticmethod
    def _line_to_dict(line) -> dict:
        return SalesOrderLineOutSchema.model_validate(line).model_dump(mode="json")

    @classmethod
    async def get_list_service(
        cls,
        session: AsyncSession,
        tenant_id: str,
        sales_order_no: str | None = None,
        customer_id: int | None = None,
        status: str | None = None,
    ) -> list[dict]:
        orders = await SalesOrderCRUD.get_list(
            session,
            tenant_id,
            sales_order_no,
            customer_id,
            status,
        )
        return [
            await cls._to_dict(session, tenant_id, order, include_lines=False)
            for order in orders
        ]

    @classmethod
    async def get_detail_service(
        cls,
        session: AsyncSession,
        tenant_id: str,
        order_id: int,
    ) -> dict | None:
        order = await SalesOrderCRUD.get_by_id(session, tenant_id, order_id)
        if order is None:
            return None
        return await cls._to_dict(session, tenant_id, order)

    @staticmethod
    async def create_service(
        session: AsyncSession,
        tenant_id: str,
        data: SalesOrderCreateSchema,
    ) -> dict:
        order = await SalesOrderCRUD.create(session, tenant_id, data)
        return await SalesOrderService._to_dict(session, tenant_id, order)

    @classmethod
    async def update_service(
        cls,
        session: AsyncSession,
        tenant_id: str,
        order_id: int,
        data: SalesOrderUpdateSchema,
    ) -> dict | None:
        order = await SalesOrderCRUD.update(session, tenant_id, order_id, data)
        if order is None:
            return None
        return await cls._to_dict(session, tenant_id, order)

    @classmethod
    async def deactivate_service(
        cls,
        session: AsyncSession,
        tenant_id: str,
        order_id: int,
    ) -> dict | None:
        order = await SalesOrderCRUD.deactivate(session, tenant_id, order_id)
        if order is None:
            return None
        return await cls._to_dict(session, tenant_id, order)

    @staticmethod
    async def get_lines_service(
        session: AsyncSession,
        tenant_id: str,
        order_id: int,
    ) -> list[dict] | None:
        if await SalesOrderCRUD.get_by_id(session, tenant_id, order_id) is None:
            return None
        lines = await SalesOrderCRUD.get_lines(session, tenant_id, order_id)
        return [SalesOrderService._line_to_dict(line) for line in lines]

    @staticmethod
    async def create_line_service(
        session: AsyncSession,
        tenant_id: str,
        order_id: int,
        data: SalesOrderLineCreateSchema,
    ) -> dict:
        line = await SalesOrderCRUD.create_line(session, tenant_id, order_id, data)
        return SalesOrderService._line_to_dict(line)

    @staticmethod
    async def update_line_service(
        session: AsyncSession,
        tenant_id: str,
        order_id: int,
        line_id: int,
        data: SalesOrderLineUpdateSchema,
    ) -> dict | None:
        line = await SalesOrderCRUD.update_line(
            session, tenant_id, order_id, line_id, data
        )
        return None if line is None else SalesOrderService._line_to_dict(line)

    @staticmethod
    async def deactivate_line_service(
        session: AsyncSession,
        tenant_id: str,
        order_id: int,
        line_id: int,
    ) -> dict | None:
        line = await SalesOrderCRUD.deactivate_line(
            session, tenant_id, order_id, line_id
        )
        return None if line is None else SalesOrderService._line_to_dict(line)
