from collections.abc import Sequence

from app.api.v1.module_system.auth.schema import AuthSchema
from app.core.base_crud import CRUDBase

from .model import NoticeTemplateModel
from .schema import NoticeTemplateCreateSchema, NoticeTemplateUpdateSchema


class NoticeTemplateCRUD(CRUDBase[NoticeTemplateModel, NoticeTemplateCreateSchema, NoticeTemplateUpdateSchema]):
    """通知模板数据层"""

    def __init__(self, auth: AuthSchema) -> None:
        self.auth = auth
        super().__init__(model=NoticeTemplateModel, auth=auth)

    async def get_by_id_crud(self, id: int, preload: list | None = None) -> NoticeTemplateModel | None:
        return await self.get(id=id, preload=preload)

    async def get_list_crud(
        self,
        search: dict | None = None,
        order_by: list | None = None,
        preload: list | None = None,
    ) -> Sequence[NoticeTemplateModel]:
        return await self.list(search=search, order_by=order_by, preload=preload)

    async def create_obj_crud(self, data: NoticeTemplateCreateSchema) -> NoticeTemplateModel | None:
        return await self.create(data=data)

    async def update_obj_crud(self, id: int, data: NoticeTemplateUpdateSchema) -> NoticeTemplateModel | None:
        return await self.update(id=id, data=data)

    async def delete_obj_crud(self, ids: list[int]) -> None:
        return await self.delete(ids=ids)

    async def set_available_crud(self, ids: list[int], status: str) -> None:
        return await self.set(ids=ids, status=status)
