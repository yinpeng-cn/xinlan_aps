from collections.abc import Sequence
from datetime import datetime
from typing import Any
import json
import uuid

from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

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
        """
        批量设置用户角色

        参数:
        - user_ids (list[int]): 用户ID列表
        - role_ids (list[int]): 角色ID列表

        返回:
        - None:

        注意：分配角色后会自动同步该角色的菜单关联到用户所属租户，
        确保用户登录后能正确查询到菜单。
        """
        # 获取目标用户所属的 tenant_id（非操作者的租户），保证租户一致性
        user = await self.auth.db.get(self.model, user_ids[0])
        tenant_id = user.tenant_id if user else (self.auth.tenant_id or "1")
        # 去重 role_ids
        unique_role_ids = list(dict.fromkeys(role_ids))
        # 先删除本租户下的现有关联
        await self.auth.db.execute(
            delete(UserRolesModel).where(
                UserRolesModel.user_id.in_(user_ids),
                UserRolesModel.tenant_id == tenant_id,
            )
        )
        # 批量插入新关联（含 tenant_id），使用 ON CONFLICT DO NOTHING 防止跨租户主键冲突
        if unique_role_ids:
            values = [
                {"tenant_id": tenant_id, "user_id": user_id, "role_id": role_id}
                for user_id in user_ids
                for role_id in unique_role_ids
            ]
            stmt = pg_insert(UserRolesModel).values(values)
            stmt = stmt.on_conflict_do_nothing(
                index_elements=["user_id", "role_id", "tenant_id"],
            )
            await self.auth.db.execute(stmt)

            # 同步角色菜单到用户所属租户：
            # 仅当角色属于其他租户时，才将角色自身租户的菜单复制到用户租户，
            # 确保用户登录时按自己的 tenant_id 能查询到菜单。
            # 关键修复：除了同步 sys_role_menus 关联，还需复制 sys_menu 行本身，
            # 否则登录时 MenuModel.tenant_id == auth.tenant_id 过滤会返回 0 条。
            for role_id in unique_role_ids:
                role = await self.auth.db.get(RoleModel, role_id)
                if not role:
                    continue
                # 只复制角色自身租户的菜单（权威来源），不复制其他租户的脏数据
                existing_menus = await self.auth.db.execute(
                    select(RoleMenusModel.menu_id).where(
                        RoleMenusModel.role_id == role_id,
                        RoleMenusModel.tenant_id == role.tenant_id,
                    )
                )
                menu_ids = [row[0] for row in existing_menus.fetchall()]
                if not menu_ids:
                    continue

                # Step 1: 查询角色所属租户下的原始菜单
                orig_menus_result = await self.auth.db.execute(
                    select(MenuModel).where(
                        MenuModel.id.in_(menu_ids),
                        MenuModel.tenant_id == role.tenant_id,
                    )
                )
                orig_menus = list(orig_menus_result.scalars().all())
                if not orig_menus:
                    continue

                # Step 2: 确保 sys_menu 行在用户租户中存在，构建 ID 映射
                id_mapping: dict[int, int] = {}
                for orig in orig_menus:
                    if orig.route_path:
                        # 按 route_path + tenant_id 去重（项目约定）
                        existing_result = await self.auth.db.execute(
                            select(MenuModel.id).where(
                                MenuModel.route_path == orig.route_path,
                                MenuModel.tenant_id == tenant_id,
                            )
                        )
                        eid = existing_result.scalar_one_or_none()
                        if eid:
                            id_mapping[orig.id] = eid
                            continue
                    # 菜单不存在于用户租户，复制一条新记录
                    new_id_result = await self.auth.db.execute(
                        text(
                            """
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
                            """
                        ),
                        {
                            "tenant_id": tenant_id,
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
                        },
                    )
                    new_id = new_id_result.scalar()
                    id_mapping[orig.id] = new_id

                # Step 3: 修复新复制菜单的 parent_id 引用
                for orig in orig_menus:
                    if orig.parent_id and orig.id in id_mapping:
                        new_parent = id_mapping.get(orig.parent_id)
                        if new_parent:
                            await self.auth.db.execute(
                                text(
                                    "UPDATE sys_menu SET parent_id = :pid WHERE id = :id"
                                ),
                                {"pid": new_parent, "id": id_mapping[orig.id]},
                            )

                # Step 4: 插入 sys_role_menus，使用映射后的 menu_id
                menu_values = [
                    {
                        "tenant_id": tenant_id,
                        "role_id": role_id,
                        "menu_id": id_mapping.get(mid, mid),
                    }
                    for mid in menu_ids
                ]
                menu_stmt = pg_insert(RoleMenusModel).values(menu_values)
                menu_stmt = menu_stmt.on_conflict_do_nothing(
                    index_elements=["role_id", "menu_id", "tenant_id"],
                )
                await self.auth.db.execute(menu_stmt)

        await self.auth.db.flush()

    async def set_user_positions_crud(self, user_ids: list[int], position_ids: list[int]) -> None:
        """
        批量设置用户岗位

        参数:
        - user_ids (list[int]): 用户ID列表
        - position_ids (list[int]): 岗位ID列表

        返回:
        - None:
        """
        # 获取目标用户所属的 tenant_id（非操作者的租户），保证租户一致性
        user = await self.auth.db.get(self.model, user_ids[0])
        tenant_id = user.tenant_id if user else (self.auth.tenant_id or "1")
        # 去重 position_ids
        unique_position_ids = list(dict.fromkeys(position_ids))
        # 先删除本租户下的现有关联
        await self.auth.db.execute(
            delete(UserPositionsModel).where(
                UserPositionsModel.user_id.in_(user_ids),
                UserPositionsModel.tenant_id == tenant_id,
            )
        )
        # 批量插入新关联（含 tenant_id），使用 ON CONFLICT DO UPDATE 防止跨租户主键冲突
        if unique_position_ids:
            values = [
                {"tenant_id": tenant_id, "user_id": user_id, "position_id": position_id}
                for user_id in user_ids
                for position_id in unique_position_ids
            ]
            stmt = pg_insert(UserPositionsModel).values(values)
            stmt = stmt.on_conflict_do_nothing(
                index_elements=["user_id", "position_id", "tenant_id"],
            )
            await self.auth.db.execute(stmt)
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
