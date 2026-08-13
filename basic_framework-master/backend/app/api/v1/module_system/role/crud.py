from collections.abc import Sequence

from sqlalchemy import delete, select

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
        """Resolve menu IDs for a tenant, copying missing menu rows when needed."""
        resolved_menu_ids: list[int] = []
        id_mapping: dict[int, int] = {}

        if not unique_menu_ids:
            return resolved_menu_ids, id_mapping

        existing_result = await self.auth.db.execute(
            select(MenuModel.id).where(
                MenuModel.id.in_(unique_menu_ids),
                MenuModel.tenant_id == target_tenant_id,
            )
        )
        existing_ids = set(existing_result.scalars().all())
        for menu_id in unique_menu_ids:
            if menu_id in existing_ids:
                resolved_menu_ids.append(menu_id)
                id_mapping[menu_id] = menu_id

        missing_ids = [menu_id for menu_id in unique_menu_ids if menu_id not in existing_ids]
        if not missing_ids:
            return resolved_menu_ids, id_mapping

        orig_result = await self.auth.db.execute(
            select(MenuModel).where(MenuModel.id.in_(missing_ids))
        )
        orig_menus = {menu.id: menu for menu in orig_result.scalars().all()}

        route_paths = [
            orig_menus[menu_id].route_path
            for menu_id in missing_ids
            if orig_menus.get(menu_id) and orig_menus[menu_id].route_path
        ]
        route_path_target_ids: dict[str, int] = {}
        if route_paths:
            route_result = await self.auth.db.execute(
                select(MenuModel.route_path, MenuModel.id).where(
                    MenuModel.route_path.in_(route_paths),
                    MenuModel.tenant_id == target_tenant_id,
                )
            )
            route_path_target_ids = {row[0]: row[1] for row in route_result.fetchall()}

        created_pairs: list[tuple[MenuModel, MenuModel]] = []
        for menu_id in missing_ids:
            orig = orig_menus.get(menu_id)
            if not orig:
                continue

            target_id = route_path_target_ids.get(orig.route_path) if orig.route_path else None
            if target_id is not None:
                resolved_menu_ids.append(target_id)
                id_mapping[menu_id] = target_id
                continue

            new_menu = MenuModel(
                tenant_id=target_tenant_id,
                status=orig.status,
                description=orig.description,
                name=orig.name,
                type=orig.type,
                order=orig.order,
                permission=orig.permission,
                icon=orig.icon,
                route_name=orig.route_name,
                route_path=orig.route_path,
                component_path=orig.component_path,
                redirect=orig.redirect,
                hidden=orig.hidden,
                keep_alive=orig.keep_alive,
                always_show=orig.always_show,
                title=orig.title,
                params=orig.params,
                affix=orig.affix,
                parent_id=orig.parent_id,
            )
            self.auth.db.add(new_menu)
            await self.auth.db.flush()
            resolved_menu_ids.append(new_menu.id)
            id_mapping[menu_id] = new_menu.id
            created_pairs.append((orig, new_menu))

        for orig, new_menu in created_pairs:
            new_parent_id = id_mapping.get(orig.parent_id) if orig.parent_id else None
            if new_parent_id:
                new_menu.parent_id = new_parent_id

        return list(dict.fromkeys(resolved_menu_ids)), id_mapping

    async def set_role_menus_crud(self, role_ids: list[int], menu_ids: list[int]) -> None:
        """Set menu permissions for roles."""
        if not role_ids:
            return

        role = await self.auth.db.get(self.model, role_ids[0])
        role_tenant_id = role.tenant_id if role else (self.auth.tenant_id or "1")
        unique_menu_ids = list(dict.fromkeys(menu_ids))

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
            resolved_menu_ids, _ = await self._ensure_menus_for_tenant(
                unique_menu_ids, target_tenant_id
            )

            await self.auth.db.execute(
                delete(RoleMenusModel).where(
                    RoleMenusModel.role_id.in_(role_ids),
                    RoleMenusModel.tenant_id == target_tenant_id,
                )
            )

            if resolved_menu_ids:
                self.auth.db.add_all(
                    RoleMenusModel(
                        tenant_id=target_tenant_id,
                        role_id=role_id,
                        menu_id=menu_id,
                    )
                    for role_id in role_ids
                    for menu_id in resolved_menu_ids
                )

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
        """Set data-scope departments for roles."""
        if not role_ids:
            return

        role = await self.auth.db.get(self.model, role_ids[0])
        tenant_id = role.tenant_id if role else (self.auth.tenant_id or "1")
        unique_dept_ids = list(dict.fromkeys(dept_ids))

        await self.auth.db.execute(
            delete(RoleDeptsModel).where(
                RoleDeptsModel.role_id.in_(role_ids),
                RoleDeptsModel.tenant_id == tenant_id,
            )
        )

        if unique_dept_ids:
            self.auth.db.add_all(
                RoleDeptsModel(tenant_id=tenant_id, role_id=role_id, dept_id=dept_id)
                for role_id in role_ids
                for dept_id in unique_dept_ids
            )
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
