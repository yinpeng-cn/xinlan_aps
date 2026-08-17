import json
from collections.abc import AsyncGenerator

from fastapi import Depends, Request
from redis.asyncio.client import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.auth.schema import AuthSchema
from app.api.v1.module_system.menu.model import MenuModel
from app.api.v1.module_system.position.crud import PositionCRUD
from app.api.v1.module_system.role.crud import RoleCRUD
from app.api.v1.module_system.role.model import RoleMenusModel
from app.api.v1.module_system.user.crud import UserCRUD
from app.api.v1.module_system.user.model import (
    UserModel,
    UserPositionsModel,
    UserRolesModel,
)
from app.common.enums import RedisInitKeyConfig
from app.config.setting import settings
#
from app.core.database import async_db_session
from app.core.exceptions import CustomException
from app.core.logger import log
from app.core.redis_crud import RedisCURD
from app.core.security import OAuth2Schema, decode_access_token

# ==================== 缓存 TTL 配置 ====================
USER_BASIC_CACHE_TTL = 300       # 用户基础信息缓存 5 分钟（极少变动）
USER_PERMISSIONS_CACHE_TTL = 600  # 用户权限集缓存 10 分钟（仅角色/菜单变更时变动）


async def db_getter() -> AsyncGenerator[AsyncSession, None]:
    """获取数据库会话连接

    返回:
    - AsyncSession: 数据库会话连接
    """
    async with async_db_session() as session:
        async with session.begin():
            yield session


async def redis_getter(request: Request) -> Redis | None:
    """获取Redis连接

    参数:
    - request (Request): 请求对象

    返回:
    - Redis | None: Redis连接，如果 REDIS_ENABLE=False 则返回 None
    """
    return getattr(request.app.state, "redis", None)


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(db_getter),
    redis: Redis | None = Depends(redis_getter),
    token: str = Depends(OAuth2Schema),
) -> AuthSchema:
    """获取当前用户

    参数:
    - request (Request): 请求对象
    - db (AsyncSession): 数据库会话
    - redis (Redis | None): Redis连接，当 REDIS_ENABLE=False 时为 None
    - token (str): 访问令牌

    返回:
    - AuthSchema: 认证信息模型
    """
    if not token:
        raise CustomException(msg="认证已失效", code=10401, status_code=401)

    # 处理Bearer token
    if token.startswith("Bearer"):
        token = token.split(" ")[1]

    payload = decode_access_token(token)
    if not payload or not hasattr(payload, "is_refresh") or payload.is_refresh:
        raise CustomException(msg="非法凭证", code=10401, status_code=401)

    online_user_info = payload.sub
    # 从Redis中获取用户信息
    user_info = json.loads(online_user_info)  # 确保是字典类型

    session_id = user_info.get("session_id")
    if not session_id:
        raise CustomException(msg="认证已失效", code=10401, status_code=401)



    # Redis 开启时，检查登录会话是否仍然存在。
    # 本地开发关闭 Redis 时，只验证 JWT 令牌本身，
    # 这样后端重启不会让 Swagger 的登录状态失效。
    if settings.REDIS_ENABLE:
        online_ok = await RedisCURD(redis).exists(
            key=f"{RedisInitKeyConfig.ACCESS_TOKEN.key}:{session_id}"
        )
        if not online_ok:
            raise CustomException(msg="认证已失效", code=10401, status_code=401)




    # 关闭数据权限过滤，避免当前用户查询被拦截
    auth = AuthSchema(db=db, check_data_scope=False)
    username = user_info.get("user_name")
    if not username:
        raise CustomException(msg="认证已失效", code=10401, status_code=401)

    # ---- 用户基础信息缓存 ----
    user_basic_key = f"{RedisInitKeyConfig.USER_BASIC.key}:{username}"
    cached_user_id = None
    if redis:
        try:
            cached_raw = await RedisCURD(redis).get(user_basic_key)
            if cached_raw:
                if isinstance(cached_raw, bytes):
                    cached_raw = cached_raw.decode("utf-8")
                if isinstance(cached_raw, str):
                    cached_data = json.loads(cached_raw)
                    cached_user_id = cached_data.get("user_id")
                    log.debug(f"用户基础信息命中缓存: {username}")
        except Exception as e:
            log.warning(f"用户基础信息缓存读取失败: {e}")

    # 获取用户信息（缓存命中时用 ID 快速定位，未命中时走 username 查询）
    if cached_user_id:
        user = await UserCRUD(auth).get_by_id_crud(id=cached_user_id)
    else:
        user = await UserCRUD(auth).get_by_username_crud(username=username)

    if not user:
        raise CustomException(msg="用户不存在", code=10401, status_code=401)
    if user.status == "1":
        raise CustomException(msg="用户已被停用", code=10401, status_code=401)

    # 写入用户基础信息缓存
    if redis and not cached_user_id:
        try:
            await RedisCURD(redis).set(
                user_basic_key,
                json.dumps({"user_id": user.id, "tenant_id": user.tenant_id}),
                USER_BASIC_CACHE_TTL,
            )
        except Exception as e:
            log.warning(f"用户基础信息缓存写入失败: {e}")

    # 查询用户的角色（限定当前用户所属租户，避免跨租户脏数据）
    user_roles_result = await db.execute(
        select(UserRolesModel.role_id).where(
            UserRolesModel.user_id == user.id,
            UserRolesModel.tenant_id == user.tenant_id,
        )
    )
    role_ids = [row[0] for row in user_roles_result.fetchall()]
    if role_ids:
        roles = await RoleCRUD(auth).get_list_crud(search={"id": ("in", role_ids)})
        # 过滤可用的角色
        user.roles = [role for role in roles if role and role.status == "0"]
    else:
        user.roles = []

    # 查询用户的岗位（限定当前用户所属租户）
    user_positions_result = await db.execute(
        select(UserPositionsModel.position_id).where(
            UserPositionsModel.user_id == user.id,
            UserPositionsModel.tenant_id == user.tenant_id,
        )
    )
    position_ids = [row[0] for row in user_positions_result.fetchall()]
    if position_ids:
        positions = await PositionCRUD(auth).get_list_crud(search={"id": ("in", position_ids)})
        # 过滤可用的岗位
        user.positions = [pos for pos in positions if pos and pos.status == "0"]
    else:
        user.positions = []

    # 设置请求上下文
    request.scope["user_id"] = user.id
    request.scope["user_username"] = user.username

    auth.user = user
    auth.tenant_id = user.tenant_id
    return auth


class AuthPermission:
    """权限验证类"""

    def __init__(
        self,
        permissions: list[str] | None = None,
        check_data_scope: bool = True,
        redis: Redis | None = Depends(redis_getter),
    ) -> None:
        """
        初始化权限验证

        参数:
        - permissions (list[str] | None): 权限标识列表。
        - check_data_scope (bool): 是否启用严格模式校验。
        - redis (Redis | None): Redis 连接，用于权限集缓存。
        """
        self.permissions = permissions or []
        self.check_data_scope = check_data_scope
        self.redis = redis

    async def __call__(self, auth: AuthSchema = Depends(get_current_user)) -> AuthSchema:
        """
        调用权限验证

        参数:
        - auth (AuthSchema): 认证信息对象。

        返回:
        - AuthSchema: 认证信息对象。
        """
        auth.check_data_scope = self.check_data_scope

        # 超级管理员直接通过
        if auth.user and auth.user.is_superuser:
            return auth

        # 无需验证权限
        if not self.permissions:
            return auth

        # 超级管理员权限标识
        if "*" in self.permissions or "*:*:*" in self.permissions:
            return auth

        # 检查用户是否有角色
        if not auth.user or not auth.user.roles:
            raise CustomException(msg="无权限操作", code=10403, status_code=403)

        # 获取用户所有角色的ID
        role_ids = [role.id for role in auth.user.roles if role.status == "0"]
        if not role_ids:
            raise CustomException(msg="无权限操作", code=10403, status_code=403)

        # ---- 用户权限集缓存 ----
        perm_cache_key = f"{RedisInitKeyConfig.USER_PERMISSIONS.key}:{auth.user.id}"
        cached_permissions: set[str] | None = None
        if self.redis:
            try:
                cached_raw = await RedisCURD(self.redis).get(perm_cache_key)
                if cached_raw:
                    if isinstance(cached_raw, bytes):
                        cached_raw = cached_raw.decode("utf-8")
                    if isinstance(cached_raw, str):
                        cached_permissions = set(json.loads(cached_raw))
                        log.debug(f"用户权限集命中缓存: user_id={auth.user.id}")
            except Exception as e:
                log.warning(f"用户权限集缓存读取失败: {e}")

        if cached_permissions is not None:
            user_permissions = cached_permissions
        else:
            # 通过关联表查询角色对应的菜单ID
            role_menus_result = await auth.db.execute(
                select(RoleMenusModel.menu_id).where(RoleMenusModel.role_id.in_(role_ids))
            )
            menu_ids = list(set(row[0] for row in role_menus_result.fetchall()))

            # 查询菜单并获取权限标识
            user_permissions = set()
            if menu_ids:
                menus_result = await auth.db.execute(
                    select(MenuModel).where(
                        MenuModel.id.in_(menu_ids),
                        MenuModel.status == "0",
                    )
                )
                menus = menus_result.scalars().all()
                user_permissions = {
                    menu.permission for menu in menus if menu.permission
                }

            # 写入权限集缓存
            if self.redis:
                try:
                    await RedisCURD(self.redis).set(
                        perm_cache_key,
                        json.dumps(list(user_permissions)),
                        USER_PERMISSIONS_CACHE_TTL,
                    )
                except Exception as e:
                    log.warning(f"用户权限集缓存写入失败: {e}")

        # 权限验证 - 满足任一权限即可
        if not any(perm in user_permissions for perm in self.permissions):
            log.error(f"用户缺少任何所需的权限: {self.permissions}")
            raise CustomException(msg="无权限操作", code=10403, status_code=403)

        return auth
