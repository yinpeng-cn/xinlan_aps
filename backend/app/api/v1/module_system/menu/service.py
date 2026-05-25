import json
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import inspect as sa_inspect

from app.api.v1.module_system.auth.schema import AuthSchema
from app.core.base_schema import BatchSetAvailable
from app.core.exceptions import CustomException
from app.core.logger import log
from app.core.redis_crud import RedisCURD
from app.utils.common_util import (
    get_child_id_map,
    get_child_recursion,
    get_parent_id_map,
    get_parent_recursion,
    traversal_to_tree,
)

from .crud import MenuCRUD
from .model import MenuModel
from .schema import (
    MenuCreateSchema,
    MenuOutSchema,
    MenuQueryParam,
    MenuUpdateSchema,
)

if TYPE_CHECKING:
    from redis.asyncio.client import Redis

# 菜单树缓存 TTL（秒）= 6个月
MENU_TREE_CACHE_TTL = 86400 * 180

# 缓存 MenuModel 的列名，避免每次转换都调用 inspect
_MENU_COLUMN_KEYS: list[str] = []


def _get_menu_column_keys() -> list[str]:
    """获取 MenuModel 的所有列名（带缓存）"""
    global _MENU_COLUMN_KEYS
    if not _MENU_COLUMN_KEYS:
        mapper = sa_inspect(MenuModel).mapper
        _MENU_COLUMN_KEYS = [c.key for c in mapper.columns]
    return _MENU_COLUMN_KEYS


def _menu_to_dict(menu) -> dict:
    """
    将 MenuModel 直接转为字典，跳过 Pydantic model_validate 开销。
    
    输出格式与 MenuOutSchema.model_dump() 一致：
    - datetime → "%Y-%m-%d %H:%M:%S" 字符串
    - 额外添加 parent_name=None
    """
    result = {}
    for key in _get_menu_column_keys():
        val = getattr(menu, key, None)
        if isinstance(val, datetime):
            val = val.strftime("%Y-%m-%d %H:%M:%S")
        result[key] = val
    result["parent_name"] = None
    return result


def _menu_tree_cache_key(tenant_id: str) -> str:
    """生成菜单树缓存键"""
    return f"menu:tree:{tenant_id}"


async def _invalidate_menu_cache(redis: "Redis | None", tenant_id: str) -> None:
    """清除指定租户的菜单树缓存"""
    if not redis or not tenant_id:
        return
    try:
        cache_key = _menu_tree_cache_key(tenant_id)
        await RedisCURD(redis).delete(cache_key)
        log.debug(f"菜单树缓存已清除: {cache_key}")
    except Exception as e:
        log.warning(f"清除菜单树缓存失败: {e}")


class MenuService:
    """
    菜单模块服务层
    """

    @classmethod
    async def get_menu_detail_service(cls, auth: AuthSchema, id: int) -> dict:
        """
        获取菜单详情。

        参数:
        - auth (AuthSchema): 认证对象。
        - id (int): 菜单ID。

        返回:
        - dict: 菜单详情对象。
        """
        menu = await MenuCRUD(auth).get_by_id_crud(id=id)
        # 创建实例后再设置parent_name属性
        menu_out = MenuOutSchema.model_validate(menu)
        if menu and menu.parent_id:
            parent = await MenuCRUD(auth).get_by_id_crud(id=menu.parent_id)
            if parent:
                menu_out.parent_name = parent.name

        return menu_out.model_dump()

    @classmethod
    async def get_menu_tree_service(
        cls,
        auth: AuthSchema,
        redis: "Redis | None" = None,
        search: MenuQueryParam | None = None,
        order_by: list[dict] | None = None,
    ) -> list[dict]:
        """
        获取菜单树形列表（优先从 Redis 缓存读取）。

        参数:
        - auth (AuthSchema): 认证对象。
        - redis (Redis | None): Redis 连接，可为 None。
        - search (MenuQueryParam | None): 查询参数对象。
        - order_by (list[dict] | None): 排序参数列表。

        返回:
        - list[dict]: 菜单树形列表对象。
        """
        tid = auth.tenant_id
        if tid:
            cache_key = _menu_tree_cache_key(tid)
            if redis:
                try:
                    cached = await RedisCURD(redis).get(cache_key)
                    if cached:
                        if isinstance(cached, bytes):
                            cached = cached.decode("utf-8")
                        if isinstance(cached, str):
                            log.debug(f"菜单树命中缓存: {cache_key}")
                            return json.loads(cached)
                except Exception as e:
                    log.warning(f"读取菜单树缓存失败: {e}")

        # 缓存未命中，从数据库查询
        menu_list = await MenuCRUD(auth).get_tree_list_crud(
            search=search.__dict__ if search else None, order_by=order_by
        )
        # 轻量转换：跳过 Pydantic，直接 model → dict
        menu_dict_list = [_menu_to_dict(menu) for menu in menu_list]
        # 使用traversal_to_tree构建树形结构
        tree = traversal_to_tree(menu_dict_list)

        # 写入缓存
        if tid and redis:
            try:
                await RedisCURD(redis).set(cache_key, tree, MENU_TREE_CACHE_TTL)
                log.debug(f"菜单树写入缓存: {cache_key}")
            except Exception as e:
                log.warning(f"写入菜单树缓存失败: {e}")

        return tree

    @classmethod
    async def create_menu_service(cls, auth: AuthSchema, data: MenuCreateSchema, redis: "Redis | None" = None) -> dict:
        """
        创建菜单。

        参数:
        - auth (AuthSchema): 认证对象。
        - data (MenuCreateSchema): 创建参数对象。
        - redis (Redis | None): Redis 连接。

        返回:
        - dict: 创建的菜单对象。
        """
        menu = await MenuCRUD(auth).get(name=data.name)
        if menu:
            raise CustomException(msg="创建失败，该菜单已存在")

        new_menu = await MenuCRUD(auth).create(data=data)
        await _invalidate_menu_cache(redis, auth.tenant_id)
        new_menu_dict = MenuOutSchema.model_validate(new_menu).model_dump()
        return new_menu_dict

    @classmethod
    async def update_menu_service(cls, auth: AuthSchema, id: int, data: MenuUpdateSchema, redis: "Redis | None" = None) -> dict:
        """
        更新菜单。

        参数:
        - auth (AuthSchema): 认证对象。
        - id (int): 菜单ID。
        - data (MenuUpdateSchema): 更新参数对象。
        - redis (Redis | None): Redis 连接。

        返回:
        - dict: 更新的菜单对象。
        """
        menu = await MenuCRUD(auth).get_by_id_crud(id=id)
        if not menu:
            raise CustomException(msg="更新失败，该菜单不存在")
        exist_menu = await MenuCRUD(auth).get(name=data.name)
        if exist_menu and exist_menu.id != id:
            raise CustomException(msg="更新失败，菜单名称重复")

        if data.parent_id:
            parent_menu = await MenuCRUD(auth).get_by_id_crud(id=data.parent_id)
            if not parent_menu:
                raise CustomException(msg="更新失败，父级菜单不存在")
            data.parent_name = parent_menu.name
        new_menu = await MenuCRUD(auth).update(id=id, data=data)

        await cls.set_menu_available_service(
            auth=auth, data=BatchSetAvailable(ids=[id], status=data.status), redis=redis
        )

        await _invalidate_menu_cache(redis, auth.tenant_id)
        new_menu_dict = MenuOutSchema.model_validate(new_menu).model_dump()
        return new_menu_dict

    @classmethod
    async def delete_menu_service(cls, auth: AuthSchema, ids: list[int], redis: "Redis | None" = None) -> None:
        """
        删除菜单。

        参数:
        - auth (AuthSchema): 认证对象。
        - ids (list[int]): 菜单ID列表。
        - redis (Redis | None): Redis 连接。

        返回:
        - None
        """
        if len(ids) < 1:
            raise CustomException(msg="删除失败，删除对象不能为空")

        # 获取所有菜单列表，用于构建树形关系
        all_menus = await MenuCRUD(auth).get_list_crud()

        # 构建子菜单ID映射
        child_id_map = get_child_id_map(model_list=all_menus)

        # 收集所有需要删除的菜单ID，包括直接指定的ID和它们的所有子菜单ID
        delete_ids_set = set()

        for id in ids:
            # 递归获取该ID的所有子菜单ID
            all_descendants = get_child_recursion(id=id, id_map=child_id_map)
            delete_ids_set.update(all_descendants)

        # 将集合转换为列表
        delete_ids = list(delete_ids_set)

        # 执行批量删除操作
        await MenuCRUD(auth).delete(ids=delete_ids)
        await _invalidate_menu_cache(redis, auth.tenant_id)

    @classmethod
    async def set_menu_available_service(cls, auth: AuthSchema, data: BatchSetAvailable, redis: "Redis | None" = None) -> None:
        """
        递归获取所有父、子级菜单，然后批量修改菜单可用状态。

        参数:
        - auth (AuthSchema): 认证对象。
        - data (BatchSetAvailable): 批量设置可用参数对象。
        - redis (Redis | None): Redis 连接。

        返回:
        - None
        """
        menu_list = await MenuCRUD(auth).get_list_crud()
        total_ids = []

        if data.status == "0":
            # 激活，则需要把所有父级菜单都激活
            id_map = get_parent_id_map(model_list=menu_list)
            for menu_id in data.ids:
                enable_ids = get_parent_recursion(id=menu_id, id_map=id_map)
                total_ids.extend(enable_ids)
        else:
            # 禁止，则需要把所有子级菜单都禁止
            id_map = get_child_id_map(model_list=menu_list)
            for menu_id in data.ids:
                disable_ids = get_child_recursion(id=menu_id, id_map=id_map)
                total_ids.extend(disable_ids)

        await MenuCRUD(auth).set_available_crud(ids=total_ids, status=data.status)
        await _invalidate_menu_cache(redis, auth.tenant_id)
