from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import delete, select

from app.api.v1.module_system.auth.schema import AuthSchema
from app.api.v1.module_system.menu.model import MenuModel
from app.core.base_crud import CRUDBase

from .model import UserPositionsModel, UserRolesModel, UserModel
from app.api.v1.module_system.role.model import RoleMenusModel, RoleModel
from .schema import (
    UserCreateSchema,
    UserForgetPasswordSchema,
    UserUpdateSchema,
)


class UserCRUD(CRUDBase[UserModel, UserCreateSchema, UserUpdateSchema]):
    """用户模块数据层"""

    def __init__(self, auth: AuthSchema) -> None:
        """
        初始化用户CRUD

        参数:
        - auth (AuthSchema): 认证信息模型
        """
        self.auth = auth
        super().__init__(model=UserModel, auth=auth)

    async def get_by_id_crud(
        self, id: int, preload: list[str | Any] | None = None
    ) -> UserModel | None:
        """
        根据id获取用户信息

        参数:
        - id (int): 用户ID
        - preload (list[str | Any] | None): 预加载关系，未提供时使用模型默认项

        返回:
        - UserModel | None: 用户信息,如果不存在则为None
        """
        return await self.get(
            preload=preload,
            id=id,
        )

    async def get_by_username_crud(
        self, username: str, preload: list[str | Any] | None = None
    ) -> UserModel | None:
        """
        根据用户名获取用户信息

        参数:
        - username (str): 用户名
        - preload (list[str | Any] | None): 预加载关系，未提供时使用模型默认项

        返回:
        - UserModel | None: 用户信息,如果不存在则为None
        """
        return await self.get(
            preload=preload,
            username=username,
        )

    async def get_by_mobile_crud(
        self, mobile: str, preload: list[str | Any] | None = None
    ) -> UserModel | None:
        """
        根据手机号获取用户信息

        参数:
        - mobile (str): 手机号
        - preload (list[str | Any] | None): 预加载关系，未提供时使用模型默认项

        返回:
        - UserModel | None: 用户信息,如果不存在则为None
        """
        return await self.get(
            preload=preload,
            mobile=mobile,
        )

    async def get_list_crud(
        self,
        search: dict | None = None,
        order_by: list[dict[str, str]] | None = None,
        preload: list[str | Any] | None = None,
    ) -> Sequence[UserModel]:
        """
        获取用户列表

        参数:
        - search (dict | None): 查询参数对象。
        - order_by (list[dict[str, str]] | None): 排序参数列表。
        - preload (list[str | Any] | None): 预加载关系，未提供时使用模型默认项

        返回:
        - Sequence[UserModel]: 用户列表
        """
        return await self.list(
            search=search,
            order_by=order_by,
            preload=preload,
        )

    async def update_last_login_crud(self, id: int) -> UserModel | None:
        """
        更新用户最后登录时间

        参数:
        - id (int): 用户ID

        返回:
        - UserModel | None: 更新后的用户信息
        """
        return await self.update(id=id, data={"last_login": datetime.now()})

    async def set_available_crud(self, ids: list[int], status: str) -> None:
        """
        批量设置用户可用状态

        参数:
        - ids (list[int]): 用户ID列表
        - status (bool): 可用状态

        返回:
        - None:
        """
        await self.set(ids=ids, status=status)

    async def set_user_roles_crud(self, user_ids: list[int], role_ids: list[int]) -> None:
        """Batch assign roles to users and keep tenant menu links available."""
        if not user_ids:
            return

        user = await self.auth.db.get(self.model, user_ids[0])
        tenant_id = user.tenant_id if user else (self.auth.tenant_id or "1")
        unique_role_ids = list(dict.fromkeys(role_ids))

        await self.auth.db.execute(
            delete(UserRolesModel).where(
                UserRolesModel.user_id.in_(user_ids),
                UserRolesModel.tenant_id == tenant_id,
            )
        )

        if unique_role_ids:
            self.auth.db.add_all(
                UserRolesModel(tenant_id=tenant_id, user_id=user_id, role_id=role_id)
                for user_id in user_ids
                for role_id in unique_role_ids
            )

            for role_id in unique_role_ids:
                role = await self.auth.db.get(RoleModel, role_id)
                if not role:
                    continue

                existing_menus = await self.auth.db.execute(
                    select(RoleMenusModel.menu_id).where(
                        RoleMenusModel.role_id == role_id,
                        RoleMenusModel.tenant_id == role.tenant_id,
                    )
                )
                menu_ids = [row[0] for row in existing_menus.fetchall()]
                if not menu_ids:
                    continue

                orig_menus_result = await self.auth.db.execute(
                    select(MenuModel).where(
                        MenuModel.id.in_(menu_ids),
                        MenuModel.tenant_id == role.tenant_id,
                    )
                )
                orig_menus = list(orig_menus_result.scalars().all())
                if not orig_menus:
                    continue

                id_mapping: dict[int, int] = {}
                for orig in orig_menus:
                    if orig.route_path:
                        existing_result = await self.auth.db.execute(
                            select(MenuModel.id).where(
                                MenuModel.route_path == orig.route_path,
                                MenuModel.tenant_id == tenant_id,
                            )
                        )
                        existing_id = existing_result.scalar_one_or_none()
                        if existing_id:
                            id_mapping[orig.id] = existing_id
                            continue

                    new_menu = MenuModel(
                        tenant_id=tenant_id,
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
                    id_mapping[orig.id] = new_menu.id

                for orig in orig_menus:
                    new_id = id_mapping.get(orig.id)
                    new_parent_id = id_mapping.get(orig.parent_id) if orig.parent_id else None
                    if new_id and new_parent_id:
                        new_menu = await self.auth.db.get(MenuModel, new_id)
                        if new_menu:
                            new_menu.parent_id = new_parent_id

                existing_links_result = await self.auth.db.execute(
                    select(RoleMenusModel.role_id, RoleMenusModel.menu_id).where(
                        RoleMenusModel.role_id == role_id,
                        RoleMenusModel.tenant_id == tenant_id,
                    )
                )
                existing_links = set(existing_links_result.fetchall())
                new_links = []
                for menu_id in menu_ids:
                    mapped_menu_id = id_mapping.get(menu_id, menu_id)
                    if (role_id, mapped_menu_id) not in existing_links:
                        new_links.append(
                            RoleMenusModel(
                                tenant_id=tenant_id,
                                role_id=role_id,
                                menu_id=mapped_menu_id,
                            )
                        )
                if new_links:
                    self.auth.db.add_all(new_links)

        await self.auth.db.flush()

    async def set_user_positions_crud(self, user_ids: list[int], position_ids: list[int]) -> None:
        """Batch assign positions to users."""
        if not user_ids:
            return

        user = await self.auth.db.get(self.model, user_ids[0])
        tenant_id = user.tenant_id if user else (self.auth.tenant_id or "1")
        unique_position_ids = list(dict.fromkeys(position_ids))

        await self.auth.db.execute(
            delete(UserPositionsModel).where(
                UserPositionsModel.user_id.in_(user_ids),
                UserPositionsModel.tenant_id == tenant_id,
            )
        )

        if unique_position_ids:
            self.auth.db.add_all(
                UserPositionsModel(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    position_id=position_id,
                )
                for user_id in user_ids
                for position_id in unique_position_ids
            )
        await self.auth.db.flush()

    async def change_password_crud(self, id: int, password_hash: str) -> UserModel:
        """
        修改用户密码

        参数:
        - id (int): 用户ID
        - password_hash (str): 密码哈希值

        返回:
        - UserModel: 更新后的用户信息
        """
        return await self.update(id=id, data=UserUpdateSchema(password=password_hash))

    async def forget_password_crud(self, id: int, password_hash: str) -> UserModel:
        """
        重置密码

        参数:
        - id (int): 用户ID
        - password_hash (str): 密码哈希值

        返回:
        - UserModel: 更新后的用户信息
        """
        return await self.update(id=id, data=UserUpdateSchema(password=password_hash))

    async def register_user_crud(self, data: UserForgetPasswordSchema) -> UserModel:
        """
        用户注册

        参数:
        - data (UserForgetPasswordSchema): 用户注册信息

        返回:
        - UserModel: 注册成功的用户信息
        """
        return await self.create(data=UserCreateSchema(**data.model_dump()))
