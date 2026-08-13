import json
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import inspect as sa_inspect, select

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


def _dedup_menus_for_superadmin(menu_dicts: list[dict], preferred_tenant_id: str) -> list[dict]:
    """
    超管菜单去重：按 route_path（或 name）去重，优先保留 preferred_tenant_id 的菜单，
    并重新映射 parent_id 确保树形结构正确。
    
    去重逻辑与 update_menu_service/delete_menu_service 中的级联逻辑一致，
    均以 route_path 作为跨租户菜单的唯一标识。
    """
    if not menu_dicts:
        return menu_dicts

    # 第一遍：按 route_path（或 name）去重，优先保留 preferred_tenant
    best: dict[str, dict] = {}
    for m in menu_dicts:
        key = m.get("route_path") or m.get("name", "")
        if not key:
            continue
        if key not in best or m.get("tenant_id") == preferred_tenant_id:
            best[key] = m

    if not best:
        return menu_dicts

    # 构建 route_path -> 最佳菜单 id 的映射
    route_to_best_id: dict[str, int] = {key: m["id"] for key, m in best.items()}

    # 构建 所有原始 menu id -> 最佳 menu id 的映射（用于 parent_id 重映射）
    old_id_to_new_id: dict[int, int] = {}
    for m in menu_dicts:
        key = m.get("route_path") or m.get("name", "")
        if key and key in route_to_best_id:
            old_id_to_new_id[m["id"]] = route_to_best_id[key]

    # 第二遍：重映射 parent_id
    result = list(best.values())
    for m in result:
        pid = m.get("parent_id")
        if pid and pid in old_id_to_new_id:
            m["parent_id"] = old_id_to_new_id[pid]
        elif pid and pid not in old_id_to_new_id:
            # 父菜单可能已被过滤（如 type=3），保留原 parent_id
            # 但确保该 parent_id 仍然存在于结果集中，否则置为 None
            if not any(r.get("id") == pid for r in result):
                m["parent_id"] = None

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
        # 非超管按租户过滤菜单树
        _search = dict(search.__dict__) if search else {}
        if tid and not (auth.user and auth.user.is_superuser):
            _search["tenant_id"] = ("eq", tid)
        menu_list = await MenuCRUD(auth).get_tree_list_crud(
            search=_search, order_by=order_by
        )
        # 轻量转换：跳过 Pydantic，直接 model → dict
        menu_dict_list = [_menu_to_dict(menu) for menu in menu_list]
        # 超管查询所有租户菜单后去重，避免重复显示
        if auth.user and auth.user.is_superuser:
            menu_dict_list = _dedup_menus_for_superadmin(menu_dict_list, tid or "1")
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
        # 同名检查限定同租户，避免超管跨租户误判重复
        if auth.tenant_id:
            existing = await auth.db.execute(
                select(MenuModel).where(
                    MenuModel.name == data.name,
                    MenuModel.tenant_id == auth.tenant_id,
                )
            )
            if existing.scalars().first():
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
        # 同名检查限定同租户，避免超管跨租户误判重复
        existing = await auth.db.execute(
            select(MenuModel).where(
                MenuModel.name == data.name,
                MenuModel.tenant_id == menu.tenant_id,
            )
        )
        exist_menu = existing.scalars().first()
        if exist_menu and exist_menu.id != id:
            raise CustomException(msg="更新失败，菜单名称重复")

        if data.parent_id:
            parent_menu = await MenuCRUD(auth).get_by_id_crud(id=data.parent_id)
            if not parent_menu:
                raise CustomException(msg="更新失败，父级菜单不存在")
            data.parent_name = parent_menu.name

        # 当前菜单先更新
        new_menu = await MenuCRUD(auth).update(id=id, data=data)

        # 超管更新菜单时，通过 route_path 同步更新所有租户的同名菜单（含 order/status/perm 等全部字段）
        cascaded_tenant_ids: set[str] = set()
        if auth.user and auth.user.is_superuser and menu.route_path:
            cascade_field_names = [
                "name", "title", "icon", "order", "route_path", "permission",
                "component_path", "redirect", "hidden", "keep_alive", "always_show",
                "status",
            ]
            cascade_fields: dict[str, object] = {}
            for fn in cascade_field_names:
                val = getattr(data, fn, None)
                if val is not None:
                    cascade_fields[fn] = val
            if cascade_fields:
                siblings = await auth.db.execute(
                    select(MenuModel.id, MenuModel.tenant_id).where(
                        MenuModel.route_path == menu.route_path,
                        MenuModel.id != id,
                    )
                )
                sibling_rows = siblings.all()
                if sibling_rows:
                    sibling_ids = [row[0] for row in sibling_rows]
                    await auth.db.execute(
                        menu.__class__.__table__.update()
                        .where(menu.__class__.id.in_(sibling_ids))
                        .values(**cascade_fields)
                    )
                    cascaded_tenant_ids = {row[1] for row in sibling_rows if row[1]}

        # 清除当前租户的缓存
        await _invalidate_menu_cache(redis, auth.tenant_id)
        # 清除被级联更新租户的缓存
        for tid in cascaded_tenant_ids:
            await _invalidate_menu_cache(redis, tid)

        await cls.set_menu_available_service(
            auth=auth, data=BatchSetAvailable(ids=[id], status=data.status), redis=redis
        )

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
        delete_ids_set = set(ids)

        for id in ids:
            # 递归获取该ID的所有子菜单ID
            all_descendants = get_child_recursion(id=id, id_map=child_id_map)
            delete_ids_set.update(all_descendants)

        # 先将集合转换为列表
        delete_ids = list(delete_ids_set)

        # 超管删除菜单前先查出 route_path，用于后续级联删除其他租户的同路径菜单
        # 必须在 delete 之前查，否则 flush 后行已消失查不到了
        cascade_routes: set[str] = set()
        cascaded_tenants: set[str] = set()
        if auth.user and auth.user.is_superuser:
            routes_result = await auth.db.execute(
                select(MenuModel.route_path).where(
                    MenuModel.id.in_(ids),
                    MenuModel.route_path.isnot(None),
                )
            )
            cascade_routes = {r[0] for r in routes_result.all()}

        # 执行批量删除操作
        await MenuCRUD(auth).delete(ids=delete_ids)
        # 清除当前租户缓存
        await _invalidate_menu_cache(redis, auth.tenant_id)

        # 超管：同步删除所有租户的同路径菜单
        if cascade_routes:
            sibling_menus = await auth.db.execute(
                select(MenuModel.id, MenuModel.tenant_id).where(
                    MenuModel.route_path.in_(list(cascade_routes)),
                )
            )
            sibling_rows = sibling_menus.all()
            if sibling_rows:
                sibling_ids = [r[0] for r in sibling_rows]
                cascaded_tenants = {r[1] for r in sibling_rows if r[1]}
                await MenuCRUD(auth).delete(ids=sibling_ids)
                for tid in cascaded_tenants:
                    await _invalidate_menu_cache(redis, tid)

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
        # 清除当前租户缓存
        await _invalidate_menu_cache(redis, auth.tenant_id)

        # 超管启用/停用菜单时，同步更新所有租户的同名菜单状态
        if auth.user and auth.user.is_superuser:
            menu_routes_result = await auth.db.execute(
                select(MenuModel.route_path).where(MenuModel.id.in_(data.ids))
            )
            routes = {r[0] for r in menu_routes_result.all() if r[0]}
            if routes:
                route_list = list(routes)
                siblings = await auth.db.execute(
                    select(MenuModel.id, MenuModel.tenant_id).where(
                        MenuModel.route_path.in_(route_list),
                        MenuModel.id.notin_(data.ids),
                    )
                )
                sibling_rows = siblings.all()
                if sibling_rows:
                    sibling_ids = [r[0] for r in sibling_rows]
                    await auth.db.execute(
                        MenuModel.__table__.update()
                        .where(MenuModel.id.in_(sibling_ids))
                        .values(status=data.status)
                    )
                    for r in sibling_rows:
                        if r[1]:
                            await _invalidate_menu_cache(redis, r[1])
