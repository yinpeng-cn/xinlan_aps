import json
import uuid
from collections.abc import Sequence

from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.api.v1.module_system.auth.schema import AuthSchema
from app.api.v1.module_system.menu.model import MenuModel
from app.api.v1.module_system.user.model import UserRolesModel
from app.core.base_crud import CRUDBase

from .model import RoleDeptsModel, RoleMenusModel, RoleModel
from .schema import RoleCreateSchema, RoleUpdateSchema


class RoleCRUD(CRUDBase[RoleModel, RoleCreateSchema, RoleUpdateSchema]):
    """角色模块数据层"""

    def __init__(self, auth: AuthSchema) -> None:
        """
        初始化角色模块数据层

        参数:
        - auth (AuthSchema): 认证信息模型
        """
        self.auth = auth
        super().__init__(model=RoleModel, auth=auth)

    async def get_by_id_crud(self, id: int, preload: list | None = None) -> RoleModel | None:
        """
        根据id获取角色信息

        参数:
        - id (int): 角色ID
        - preload (list | None): 预加载选项

        返回:
        - RoleModel | None: 角色模型对象
        """
        return await self.get(id=id, preload=preload)

    async def get_list_crud(
        self,
        search: dict | None = None,
        order_by: list | None = None,
        preload: list | None = None,
    ) -> Sequence[RoleModel]:
        """
        获取角色列表

        参数:
        - search (dict | None): 查询参数
        - order_by (list | None): 排序参数
        - preload (list | None): 预加载选项

        返回:
        - Sequence[RoleModel]: 角色模型对象列表
        """
        return await self.list(search=search, order_by=order_by, preload=preload)

    async def _ensure_menus_for_tenant(
        self,
        unique_menu_ids: list[int],
        target_tenant_id: str,
    ) -> tuple[list[int], dict[int, int]]:
        """
        将菜单ID解析到指定租户，确保菜单行存在于该租户中。
        批量查询优化：避免逐条N+1查询，减少数据库往返。

        返回:
        - resolved_menu_ids: 目标租户中可用的菜单ID列表
        - id_mapping: 原始菜单ID -> 目标租户菜单ID 的映射
        """
        resolved_menu_ids: list[int] = []
        id_mapping: dict[int, int] = {}

        if not unique_menu_ids:
            return resolved_menu_ids, id_mapping

        # 批量检查：哪些菜单ID在目标租户中已存在（1次查询代替N次）
        existing_result = await self.auth.db.execute(
            select(MenuModel.id, MenuModel.id).where(
                MenuModel.id.in_(unique_menu_ids),
                MenuModel.tenant_id == target_tenant_id,
            )
        )
        existing_ids = set(row[0] for row in existing_result.fetchall())

        # 标记已存在的菜单
        for mid in unique_menu_ids:
            if mid in existing_ids:
                resolved_menu_ids.append(mid)
                id_mapping[mid] = mid

        # 需要复制的菜单ID
        missing_ids = [mid for mid in unique_menu_ids if mid not in existing_ids]
        if not missing_ids:
            return resolved_menu_ids, id_mapping

        # 批量查询原始菜单
        orig_result = await self.auth.db.execute(
            select(MenuModel).where(MenuModel.id.in_(missing_ids))
        )
        orig_menus = {m.id: m for m in orig_result.scalars().all()}

        # 收集所有route_path用于批量查找
        route_paths = [orig_menus[mid].route_path for mid in missing_ids if orig_menus.get(mid) and orig_menus[mid].route_path]
        route_path_target_ids: dict[str, int] = {}
        if route_paths:
            route_result = await self.auth.db.execute(
                select(MenuModel.route_path, MenuModel.id).where(
                    MenuModel.route_path.in_(route_paths),
                    MenuModel.tenant_id == target_tenant_id,
                )
            )
            route_path_target_ids = {row[0]: row[1] for row in route_result.fetchall()}

        # 需要新建的菜单（批量INSERT）
        menus_to_insert: list[dict] = []
        insert_map: dict[int, int] = {}  # 临时索引映射: missing_ids索引 -> 实际菜单ID
        for idx, mid in enumerate(missing_ids):
            orig = orig_menus.get(mid)
            if not orig:
                continue

            target_id = route_path_target_ids.get(orig.route_path) if orig.route_path else None

            if target_id is not None:
                resolved_menu_ids.append(target_id)
                id_mapping[mid] = target_id
            else:
                # 收集待批量插入的菜单数据
                menus_to_insert.append({
                    "tenant_id": target_tenant_id,
                    "uuid": uuid.uuid4().hex,
                    "status": orig.status,
                    "description": orig.description,
                    "name": orig.name,
                    "type": orig.type,
                    "order": orig.order,
                    "permission": orig.permission,
                    "icon": orig.icon,
                    "route_name": orig.route_name,
                    "route_path": orig.route_path,
                    "component_path": orig.component_path,
                    "redirect": orig.redirect,
                    "hidden": orig.hidden,
                    "keep_alive": orig.keep_alive,
                    "always_show": orig.always_show,
                    "title": orig.title,
                    "params": json.dumps(orig.params) if orig.params else "[]",
                    "affix": orig.affix,
                    "parent_id": orig.parent_id,
                })
                insert_map[len(menus_to_insert) - 1] = mid

        # 批量INSERT菜单并获取新ID
        if menus_to_insert:
            for i, menu_data in enumerate(menus_to_insert):
                new_id_result = await self.auth.db.execute(
                    text("""
                        INSERT INTO sys_menu
                        (tenant_id, uuid, status, description, created_time, updated_time,
                         name, type, "order", permission, icon, route_name, route_path,
                         component_path, redirect, hidden, keep_alive, always_show,
                         title, params, affix, parent_id)
                        VALUES
                        (:tenant_id, :uuid, :status, :description, now(), now(),
                         :name, :type, :order, :permission, :icon, :route_name, :route_path,
                         :component_path, :redirect, :hidden, :keep_alive, :always_show,
                         :title, :params, :affix, :parent_id)
                        RETURNING id
                    """),
                    menu_data,
                )
                new_id = new_id_result.scalar()
                if new_id is not None and i in insert_map:
                    target_id = new_id
                    resolved_menu_ids.append(target_id)
                    id_mapping[insert_map[i]] = target_id

        return resolved_menu_ids, id_mapping

    async def set_role_menus_crud(self, role_ids: list[int], menu_ids: list[int]) -> None:
        """
        设置角色的菜单权限

        参数:
        - role_ids (List[int]): 角色ID列表
        - menu_ids (List[int]): 菜单ID列表

        返回:
        - None

        注意：当超管编辑跨租户角色的菜单权限时，菜单树加载的是超管租户的菜单ID，
        这些ID在角色所属租户中可能不存在，此处会自动将菜单复制到所有持有该角色的租户。
        """
        # 获取目标角色所属的 tenant_id（非操作者的租户），保证租户一致性
        role = await self.auth.db.get(self.model, role_ids[0])
        role_tenant_id = role.tenant_id if role else (self.auth.tenant_id or "1")
        unique_menu_ids = list(dict.fromkeys(menu_ids))

        # 收集所有需要同步的租户：角色自身租户 + 分配了该角色的其他租户
        target_tenants: set[str] = {role_tenant_id}
        other_result = await self.auth.db.execute(
            select(UserRolesModel.tenant_id).where(
                UserRolesModel.role_id.in_(role_ids),
                UserRolesModel.tenant_id != role_tenant_id,
            ).distinct()
        )
        for row in other_result.fetchall():
            target_tenants.add(row[0])

        for target_tenant_id in target_tenants:
            # Step 1: 将菜单ID映射到目标租户（不存在则自动复制）
            resolved_menu_ids, id_mapping = await self._ensure_menus_for_tenant(
                unique_menu_ids, target_tenant_id
            )

            # Step 2: 修复新复制菜单的 parent_id 引用
            for mid in unique_menu_ids:
                new_id = id_mapping.get(mid)
                if new_id and new_id != mid:
                    orig = await self.auth.db.get(MenuModel, mid)
                    if orig and orig.parent_id:
                        new_parent = id_mapping.get(orig.parent_id)
                        if new_parent:
                            await self.auth.db.execute(
                                text("UPDATE sys_menu SET parent_id = :pid WHERE id = :id"),
                                {"pid": new_parent, "id": new_id},
                            )

            # Step 3: 先删除目标租户下该角色的现有关联
            await self.auth.db.execute(
                delete(RoleMenusModel).where(
                    RoleMenusModel.role_id.in_(role_ids),
                    RoleMenusModel.tenant_id == target_tenant_id,
                )
            )
            # Step 4: 批量插入新关联
            if resolved_menu_ids:
                values = [
                    {"tenant_id": target_tenant_id, "role_id": role_id, "menu_id": menu_id}
                    for role_id in role_ids
                    for menu_id in resolved_menu_ids
                ]
                stmt = pg_insert(RoleMenusModel).values(values)
                stmt = stmt.on_conflict_do_nothing(
                    index_elements=["role_id", "menu_id", "tenant_id"],
                )
                await self.auth.db.execute(stmt)

        await self.auth.db.flush()

    async def set_role_data_scope_crud(self, role_ids: list[int], data_scope: int) -> None:
        """
        设置角色的数据范围

        参数:
        - role_ids (list[int]): 角色ID列表
        - data_scope (int): 数据范围

        返回:
        - None
        """
        await self.set(ids=role_ids, data_scope=data_scope)

    async def set_role_depts_crud(self, role_ids: list[int], dept_ids: list[int]) -> None:
        """
        设置角色的部门权限

        参数:
        - role_ids (list[int]): 角色ID列表
        - dept_ids (list[int]): 部门ID列表

        返回:
        - None
        """
        # 获取目标角色所属的 tenant_id（非操作者的租户），保证租户一致性
        role = await self.auth.db.get(self.model, role_ids[0])
        tenant_id = role.tenant_id if role else (self.auth.tenant_id or "1")
        # 去重 dept_ids
        unique_dept_ids = list(dict.fromkeys(dept_ids))
        # 先删除本租户下该角色的现有关联
        await self.auth.db.execute(
            delete(RoleDeptsModel).where(
                RoleDeptsModel.role_id.in_(role_ids),
                RoleDeptsModel.tenant_id == tenant_id,
            )
        )
        # 批量插入新关联
        if unique_dept_ids:
            values = [
                {"tenant_id": tenant_id, "role_id": role_id, "dept_id": dept_id}
                for role_id in role_ids
                for dept_id in unique_dept_ids
            ]
            stmt = pg_insert(RoleDeptsModel).values(values)
            stmt = stmt.on_conflict_do_nothing(
                index_elements=["role_id", "dept_id", "tenant_id"],
            )
            await self.auth.db.execute(stmt)
        await self.auth.db.flush()

    async def set_available_crud(self, ids: list[int], status: str) -> None:
        """
        设置角色的可用状态

        参数:
        - ids (list[int]): 角色ID列表
        - status (str): 可用状态

        返回:
        - None
        """
        await self.set(ids=ids, status=status)
