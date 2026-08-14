from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .model import CustomerModel


class CustomerCRUD:
    
    @staticmethod
    async def get_list(
        session: AsyncSession,
        customer_name: str | None = None,
        customer_level: str | None = None,
    ) -> Sequence[CustomerModel]:
        statement = select(CustomerModel)

        if customer_name:
            statement = statement.where(
                CustomerModel.customer_name.ilike(f"%{customer_name.strip()}%")
            )

        if customer_level:
            statement = statement.where(
                CustomerModel.customer_level == customer_level
            )

        statement = statement.order_by(
            CustomerModel.priority_score.desc(),
            CustomerModel.id,
        )

        result = await session.scalars(statement)
        return result.all()

    @staticmethod
    async def get_by_id(
        session: AsyncSession,
        customer_id: int,
    ) -> CustomerModel | None:
        # 按主键查询一条客户数据。
        statement = select(CustomerModel).where(
            CustomerModel.id == customer_id
        )
        return await session.scalar(statement)   