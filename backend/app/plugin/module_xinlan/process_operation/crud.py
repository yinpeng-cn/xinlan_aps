from collections.abc import Sequence
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.tenant.model import TenantModel
from app.core.exceptions import CustomException

from ..process_route.model import OperationModel
from ..process_route.schema import OperationCreateSchema, OperationUpdateSchema


class OperationCRUD:
    """工艺字典的数据访问层。"""

    @staticmethod
    async def get_list(
        session: AsyncSession,
        tenant_id: str,
        operation_code: str | None = None,
        status: str | None = None,
    ) -> Sequence[OperationModel]:
        """查询当前租户的工艺字典。"""
        statement = select(OperationModel).where(
            OperationModel.tenant_id == tenant_id
        )
        if operation_code:
            statement = statement.where(
                OperationModel.operation_code == operation_code.strip()
            )
        if status:
            statement = statement.where(
                OperationModel.status == status.strip()
            )
        statement = statement.order_by(
            OperationModel.operation_code,
            OperationModel.id,
        )
        result = await session.scalars(statement)
        return result.all()

    @staticmethod
    async def get_by_id(
        session: AsyncSession,
        tenant_id: str,
        operation_id: int,
    ) -> OperationModel | None:
        """按 ID 查询工艺字典，并限制在当前租户内。"""
        return await session.scalar(
            select(OperationModel).where(
                OperationModel.id == operation_id,
                OperationModel.tenant_id == tenant_id,
            )
        )

    @staticmethod
    async def create(
        session: AsyncSession,
        tenant_id: str,
        data: OperationCreateSchema,
    ) -> OperationModel:
        """新增工艺字典，并阻止同租户编码重复。"""
        operation_code = data.operation_code.strip()
        duplicate = await session.scalar(
            select(OperationModel.id).where(
                OperationModel.tenant_id == tenant_id,
                OperationModel.operation_code == operation_code,
            )
        )
        if duplicate is not None:
            raise CustomException(msg="工艺编码已存在", status_code=400)

        tenant_name = await session.scalar(
            select(TenantModel.name).where(TenantModel.id == int(tenant_id))
        )
        if not tenant_name:
            raise CustomException(msg="当前租户不存在", status_code=400)

        now = datetime.now(timezone.utc)
        model = OperationModel(
            **data.model_dump(),
            operation_code=operation_code,
            operation_name=data.operation_name.strip(),
            tenant_id=tenant_id,
            tenant_name=tenant_name,
            created_time=now,
            updated_time=now,
            version=1,
        )
        session.add(model)
        await session.flush()
        await session.refresh(model)
        return model

    @staticmethod
    async def update(
        session: AsyncSession,
        tenant_id: str,
        operation_id: int,
        update_data: OperationUpdateSchema,
    ) -> OperationModel | None:
        """修改工艺字典，只更新实际传入的字段。"""
        model = await OperationCRUD.get_by_id(
            session,
            tenant_id,
            operation_id,
        )
        if model is None:
            return None

        data = update_data.model_dump(
            exclude_unset=True,
            exclude_none=True,
        )
        new_code = data.get("operation_code", model.operation_code).strip()
        duplicate = await session.scalar(
            select(OperationModel.id).where(
                OperationModel.tenant_id == tenant_id,
                OperationModel.operation_code == new_code,
                OperationModel.id != operation_id,
            )
        )
        if duplicate is not None:
            raise CustomException(msg="修改后的工艺编码已存在", status_code=400)

        for field_name, field_value in data.items():
            if field_name in {"operation_code", "operation_name"}:
                field_value = field_value.strip()
            setattr(model, field_name, field_value)
        model.updated_time = datetime.now(timezone.utc)
        model.version = (model.version or 0) + 1
        await session.flush()
        await session.refresh(model)
        return model

    @staticmethod
    async def deactivate(
        session: AsyncSession,
        tenant_id: str,
        operation_id: int,
    ) -> OperationModel | None:
        """停用工艺字典，保留历史引用。"""
        model = await OperationCRUD.get_by_id(
            session,
            tenant_id,
            operation_id,
        )
        if model is None:
            return None
        model.status = "INACTIVE"
        model.updated_time = datetime.now(timezone.utc)
        model.version = (model.version or 0) + 1
        await session.flush()
        await session.refresh(model)
        return model
