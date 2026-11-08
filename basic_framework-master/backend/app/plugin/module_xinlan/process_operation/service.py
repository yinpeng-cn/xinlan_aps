from ..process_route.schema import (
    OperationCreateSchema,
    OperationOutSchema,
    OperationUpdateSchema,
)
from .crud import OperationCRUD


class OperationService:
    """工艺字典业务层。"""

    @staticmethod
    def _to_dict(model) -> dict:
        return OperationOutSchema.model_validate(model).model_dump(mode="json")

    @classmethod
    async def get_list_service(
        cls,
        session,
        tenant_id: str,
        operation_code: str | None = None,
        status: str | None = None,
    ) -> list[dict]:
        rows = await OperationCRUD.get_list(
            session,
            tenant_id,
            operation_code,
            status,
        )
        return [cls._to_dict(row) for row in rows]

    @classmethod
    async def get_detail_service(
        cls,
        session,
        tenant_id: str,
        operation_id: int,
    ) -> dict | None:
        row = await OperationCRUD.get_by_id(
            session,
            tenant_id,
            operation_id,
        )
        return None if row is None else cls._to_dict(row)

    @classmethod
    async def create_service(
        cls,
        session,
        tenant_id: str,
        data: OperationCreateSchema,
    ) -> dict:
        row = await OperationCRUD.create(session, tenant_id, data)
        return cls._to_dict(row)

    @classmethod
    async def update_service(
        cls,
        session,
        tenant_id: str,
        operation_id: int,
        data: OperationUpdateSchema,
    ) -> dict | None:
        row = await OperationCRUD.update(
            session,
            tenant_id,
            operation_id,
            data,
        )
        return None if row is None else cls._to_dict(row)

    @classmethod
    async def deactivate_service(
        cls,
        session,
        tenant_id: str,
        operation_id: int,
    ) -> dict | None:
        row = await OperationCRUD.deactivate(
            session,
            tenant_id,
            operation_id,
        )
        return None if row is None else cls._to_dict(row)
