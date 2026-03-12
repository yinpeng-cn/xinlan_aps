from collections.abc import Sequence

from app.api.v1.module_system.auth.schema import AuthSchema
from app.core.base_crud import CRUDBase

from .model import DimProcessProfileModel


class ProcessProfileCRUD(CRUDBase[DimProcessProfileModel, dict, dict]):
    """工艺编号主表数据层"""

    def __init__(self, auth: AuthSchema) -> None:
        self.auth = auth
        super().__init__(model=DimProcessProfileModel, auth=auth)

    async def get_by_id(self, id: int) -> DimProcessProfileModel | None:
        """根据ID查询工艺"""
        return await self.get(id=id, preload=[])

    async def get_by_process_code(self, process_code: str) -> DimProcessProfileModel | None:
        """根据工艺编号查询"""
        return await self.get(process_code=process_code, preload=[])

    async def get_process_list(
        self,
        search: dict | None = None,
        order_by: list[dict] | None = None,
    ) -> Sequence[DimProcessProfileModel]:
        """获取工艺列表"""
        return await self.list(search=search, order_by=order_by, preload=[])

    async def create_process(self, data: dict) -> DimProcessProfileModel:
        """创建工艺"""
        return await self.create(data=data)

    async def update_process(self, id: int, data: dict) -> DimProcessProfileModel:
        """更新工艺"""
        return await self.update(id=id, data=data)

    async def delete_process(self, ids: list[int]) -> None:
        """删除工艺"""
        return await self.delete(ids=ids)

    async def update_status(self, ids: list[int], status: str) -> None:
        """更新工艺状态"""
        return await self.set(ids=ids, status=status)
