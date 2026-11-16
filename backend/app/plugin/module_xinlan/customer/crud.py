from collections.abc import Sequence
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.tenant.model import TenantModel
from app.core.exceptions import CustomException

from .model import CustomerModel
from .schema import CustomerCreateSchema, CustomerUpdateSchema


class CustomerCRUD:

    @staticmethod
    async def get_list(
        session: AsyncSession,
        tenant_id: str,
        customer_name: str | None = None,
        customer_level: str | None = None,
    ) -> Sequence[CustomerModel]:
        # 所有客户数据先按当前登录用户的租户隔离。
        statement = select(CustomerModel).where(CustomerModel.tenant_id == tenant_id)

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
        tenant_id: str,
        customer_id: int,
    ) -> CustomerModel | None:
        # 按主键查询一条客户数据。
        statement = select(CustomerModel).where(
            CustomerModel.id == customer_id,
            CustomerModel.tenant_id == tenant_id,
        )
        return await session.scalar(statement)

    @staticmethod
    async def create(
        session: AsyncSession,
        tenant_id: str,
        data: CustomerCreateSchema,
    ) -> CustomerModel:
        # 先取得前端填写的客户业务数据。
        customer_data = data.model_dump()

        # 登录信息中的 tenant_id 是文本，系统租户表主键是整数。
        # 先转换类型，再由后端查询租户名称，避免前端伪造或自行指定。
        try:
            tenant_primary_key = int(tenant_id)
        except (TypeError, ValueError) as exc:
            raise CustomException(msg="当前登录用户的租户编号无效", status_code=400) from exc

        tenant_name = await session.scalar(
            select(TenantModel.name).where(TenantModel.id == tenant_primary_key)
        )
        if not tenant_name:
            raise CustomException(msg="当前登录用户所属租户不存在", status_code=400)

        # 租户、状态、时间、版本属于系统管理字段。
        # tenant_id 来自当前已登录用户，不允许由前端请求自行指定。
        customer_data.update(
    {
        "tenant_id": tenant_id,
        "tenant_name": tenant_name,
        # 状态由请求传入（生效 ACTIVE / 停用 INACTIVE），未传时保持默认生效。
        "status": customer_data.get("status") or "ACTIVE",
        "created_time": datetime.now(timezone.utc),
        "updated_time": datetime.now(timezone.utc),
        "version": 1,
    }
)

        # 用字典创建一条客户数据库记录。
        customer = CustomerModel(**customer_data)

        # 将新记录加入本次数据库操作。
        session.add(customer)

        # 将新增数据发送给数据库，但不在这里提交事务。
        # 框架会在本次接口正常结束后自动提交。
        await session.flush()

        # 提交后重新读取一次，取得数据库自动生成的 id、时间等字段。
        await session.refresh(customer)

        return customer

    @staticmethod
    async def update(
        session: AsyncSession,
        tenant_id: str,
        customer_id: int,
        update_data: CustomerUpdateSchema,
    ) -> CustomerModel | None:
        """按客户 id 修改客户信息。找不到客户时返回 None。"""

        # 先根据 id 查询要修改的客户。
        result = await session.execute(
            select(CustomerModel).where(
                CustomerModel.id == customer_id,
                CustomerModel.tenant_id == tenant_id,
            )
        )
        customer = result.scalar_one_or_none()

        if customer is None:
            return None

        # 只取前端实际传入、且不是空值的字段。
        # 例如只传 customer_name，就只更新客户名称。
        update_dict = update_data.model_dump(exclude_unset=True, exclude_none=True)

        for field_name, field_value in update_dict.items():
            setattr(customer, field_name, field_value)

        # 记录本次修改时间，并让版本号加 1。
        customer.updated_time = datetime.now(timezone.utc)
        customer.version = (customer.version or 0) + 1

        # 执行 UPDATE，但不要 commit。
        # 框架会在接口正常结束后统一提交事务。
        await session.flush()
        await session.refresh(customer)

        return customer

    @staticmethod
    async def delete(
        session: AsyncSession,
        tenant_id: str,
        customer_id: int,
    ) -> bool:
        """按客户 ID 删除客户。找不到时返回 False。"""

        # 先查出要删除的客户，避免删除不存在的数据。
        result = await session.execute(
            select(CustomerModel).where(
                CustomerModel.id == customer_id,
                CustomerModel.tenant_id == tenant_id,
            )
        )
        customer = result.scalar_one_or_none()

        if customer is None:
            return False

        # 标记删除并发送到数据库，但不在 CRUD 层 commit。
        await session.delete(customer)
        await session.flush()

        return True
