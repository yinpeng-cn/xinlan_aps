from collections.abc import Sequence

from app.api.v1.module_system.auth.schema import AuthSchema
from app.core.base_crud import CRUDBase

from .model import TenantModel
from .schema import TenantCreateSchema, TenantUpdateSchema


class TenantCRUD(CRUDBase[TenantModel, TenantCreateSchema, TenantUpdateSchema]):
    """租户模块数据层"""

    def __init__(self, auth: AuthSchema) -> None:
        """初始化租户CRUD"""
        self.auth = auth
        super().__init__(model=TenantModel, auth=auth)

    async def get_by_id_crud(self, id: int, preload: list | None = None) -> TenantModel | None:
        """
        根据 id 获取租户信息。

        参数:
        - id (int): 租户 ID。
        - preload (list | None): 预加载关系，未提供时使用模型默认项

        返回:
        - TenantModel | None: 租户信息，未找到返回 None。
        """
        obj = await self.get(id=id, preload=preload)
        if not obj:
            return None
        return obj

    async def get_list_crud(
        self,
        search: dict | None = None,
        order_by: list[dict] | None = None,
        preload: list | None = None,
    ) -> Sequence[TenantModel]:
        """
        获取租户列表。

        参数:
        - search (dict | None): 搜索条件。
        - order_by (list[dict] | None): 排序字段列表。
        - preload (list | None): 预加载关系，未提供时使用模型默认项

        返回:
        - Sequence[TenantModel]: 租户列表。
        """
        return await self.list(search=search, order_by=order_by, preload=preload)

    async def set_available_crud(self, ids: list[int], status: str) -> None:
        """
        批量设置租户可用状态。

        参数:
        - ids (list[int]): 租户 ID 列表。
        - status (str): 可用状态。

        返回:
        - None
        """
        await self.set(ids=ids, status=status)
