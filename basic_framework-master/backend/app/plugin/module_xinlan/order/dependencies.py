"""原始订单同步接口的鉴权。

Node-RED 等内网同步程序无法走验证码登录，也不适合长期持有 JWT，
因此这两个接口支持双通道：
  1. Authorization: Bearer <JWT>，按普通用户权限校验；
  2. X-Internal-Key: <共享密钥>，密钥与租户在环境变量中配置。
共享密钥为空时该通道关闭，接口只接受 JWT。
"""

import secrets
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, Header, Request
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.auth.schema import AuthSchema
from app.config.setting import settings
from app.core.dependencies import AuthPermission, db_getter, get_current_user, redis_getter
from app.core.exceptions import CustomException
from app.core.security import CustomOAuth2PasswordBearer

_optional_bearer = CustomOAuth2PasswordBearer(
    token_url="system/auth/login",
    description="认证",
    auto_error=False,
)


def original_order_auth(
    permissions: list[str],
) -> Callable[..., Awaitable[AuthSchema]]:
    """构造鉴权依赖：内网密钥优先，其次 JWT + 权限校验。"""

    async def dependency(
        request: Request,
        db: Annotated[AsyncSession, Depends(db_getter)],
        redis: Annotated[Redis | None, Depends(redis_getter)],
        internal_key: Annotated[str | None, Header(alias="X-Internal-Key")] = None,
        token: Annotated[str | None, Depends(_optional_bearer)] = None,
    ) -> AuthSchema:
        if internal_key is not None:
            expected = settings.XINLAN_INTERNAL_KEY
            try:
                matched = bool(expected) and secrets.compare_digest(internal_key, expected)
            except TypeError:
                matched = False
            if not matched:
                raise CustomException(msg="认证失败,请登录后再试", code=10401, status_code=401)
            tenant_id = settings.XINLAN_INTERNAL_TENANT_ID or "1"
            return AuthSchema(db=db, check_data_scope=False, tenant_id=tenant_id)

        if not token:
            raise CustomException(msg="认证失败,请登录后再试", code=10401, status_code=401)
        auth = await get_current_user(request=request, db=db, redis=redis, token=token)
        return await AuthPermission(permissions, redis=redis)(auth)

    return dependency
