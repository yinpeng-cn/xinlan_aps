from sqlalchemy.ext.asyncio import AsyncSession

from .crud import CustomerCRUD
from .schema import CustomerOutSchema


class CustomerService:
    @staticmethod
    async def get_list_service(
        session: AsyncSession,
        customer_name: str | None = None,
        customer_level: str | None = None,
    ) -> list[dict]:
        # 将查询条件传给数据库查询层。
        customers = await CustomerCRUD.get_list(
            session=session,
            customer_name=customer_name,
            customer_level=customer_level,
        )

        # 将数据库对象转换为浏览器可识别的 JSON 数据。
        return [
            CustomerOutSchema.model_validate(customer).model_dump(mode="json")
            for customer in customers
        ]

    @staticmethod
    async def get_detail_service(
        session: AsyncSession,
        customer_id: int,
    ) -> dict | None:
        # 调用 CRUD 层，根据客户主键查询一条记录。
        customer = await CustomerCRUD.get_by_id(
            session=session,
            customer_id=customer_id,
        )

        # 数据库没有对应记录时，先返回 None。
        # controller.py 会根据这个结果决定是否返回“客户不存在”。
        if customer is None:
            return None

        # 将 SQLAlchemy 的客户对象转换为普通 JSON 字典。
        # mode="json" 会把时间等特殊类型转换成浏览器能识别的格式。
        return CustomerOutSchema.model_validate(customer).model_dump(mode="json")    