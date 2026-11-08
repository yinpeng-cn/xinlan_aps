from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi.responses import JSONResponse
from redis.asyncio.client import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ErrorResponse, SuccessResponse
from app.config.setting import settings
from app.common.enums import RedisInitKeyConfig
from app.core.dependencies import AuthPermission, db_getter, get_current_user, redis_getter
from app.core.exceptions import CustomException
from app.core.logger import log
from app.core.redis_crud import RedisCURD
from app.core.router_class import OperationLogRoute
from app.core.security import CustomOAuth2PasswordRequestForm
from app.utils.login_guard import list_locked_accounts, login_lock_policy, release_login_lock

from .schema import (
    AuthSchema,
    CaptchaOutSchema,
    CheckPermissionOutSchema,
    JWTOutSchema,
    LoginLockReleaseOutSchema,
    LoginSecurityOutSchema,
    LogoutPayloadSchema,
    RefreshTokenPayloadSchema,
    SSOLoginSchema,
    UserPermissionsOutSchema,
)
from .service import CaptchaService, LoginService


def _get_user_permissions(auth: AuthSchema) -> set[str]:
    """从当前认证信息中提取用户所有权限标识"""
    permissions: set[str] = set()
    if auth.user and auth.user.is_superuser:
        return permissions
    if not auth.user or not auth.user.roles:
        return permissions
    for role in auth.user.roles:
        if role.status != "0":
            continue
        for menu in role.menus or []:
            if menu.permission:
                permissions.add(menu.permission)
    return permissions

AuthRouter = APIRouter(route_class=OperationLogRoute, prefix="/auth", tags=["认证授权"])


@AuthRouter.post(
    "/login",
    summary="登录",
    description="登录",
    response_model=JWTOutSchema,
)
async def login_for_access_token_controller(
    request: Request,
    redis: Annotated[Redis | None, Depends(redis_getter)],
    login_form: Annotated[CustomOAuth2PasswordRequestForm, Depends()],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse | dict:
    """
    用户登录

    参数:
    - request (Request): FastAPI请求对象
    - login_form (CustomOAuth2PasswordRequestForm): 登录表单数据
    - db (AsyncSession): 数据库会话对象

    返回:
    - JWTOutSchema: 包含访问令牌和刷新令牌的响应模型

    异常:
    - CustomException: 认证失败时抛出异常。
    """
    login_token = await LoginService.authenticate_user_service(
        request=request, redis=redis, login_form=login_form, db=db
    )

    log.info(f"用户{login_form.username}登录成功")

    # 如果是文档请求，则不记录日志:http://localhost:8000/api/v1/docs
    if settings.DOCS_URL in request.headers.get("referer", ""):
        return login_token.model_dump()
    return SuccessResponse(data=login_token.model_dump(), msg="登录成功")


@AuthRouter.post(
    "/token/refresh",
    summary="刷新token",
    description="刷新token",
    response_model=JWTOutSchema,
    dependencies=[Depends(get_current_user)],
)
async def get_new_token_controller(
    request: Request,
    payload: RefreshTokenPayloadSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    redis: Annotated[Redis | None, Depends(redis_getter)],
) -> JSONResponse:
    """
    刷新token

    参数:
    - request (Request): FastAPI请求对象
    - payload (RefreshTokenPayloadSchema): 刷新令牌负载模型

    返回:
    - JWTOutSchema: 包含新的访问令牌和刷新令牌的响应模型

    异常:
    - CustomException: 刷新令牌失败时抛出异常。
    """
    # 解析当前的访问Token以获取用户名
    new_token = await LoginService.refresh_token_service(
        db=db, request=request, redis=redis, refresh_token=payload
    )
    token_dict = new_token.model_dump()
    log.info(f"刷新token成功: {token_dict}")
    return SuccessResponse(data=token_dict, msg="刷新成功")


@AuthRouter.get(
    "/captcha/get",
    summary="获取验证码",
    description="获取登录验证码",
    response_model=CaptchaOutSchema,
)
async def get_captcha_for_login_controller(
    redis: Annotated[Redis | None, Depends(redis_getter)],
) -> JSONResponse:
    """
    获取登录验证码

    参数:
    - redis (Redis): Redis客户端对象

    返回:
    - CaptchaOutSchema: 包含验证码图片和key的响应模型

    异常:
    - CustomException: 获取验证码失败时抛出异常。
    """
    # 获取验证码
    captcha = await CaptchaService.get_captcha_service(redis=redis)
    log.info("获取验证码成功")
    return SuccessResponse(data=captcha, msg="获取验证码成功")


@AuthRouter.post(
    "/logout",
    summary="退出登录",
    description="退出登录",
    dependencies=[Depends(get_current_user)],
)
async def logout_controller(
    payload: LogoutPayloadSchema,
    redis: Annotated[Redis | None, Depends(redis_getter)],
) -> JSONResponse:
    """
    退出登录

    参数:
    - payload (LogoutPayloadSchema): 退出登录负载模型
    - redis (Redis): Redis客户端对象

    返回:
    - JSONResponse: 包含退出登录结果的响应模型

    异常:
    - CustomException: 退出登录失败时抛出异常。
    """
    if await LoginService.logout_service(redis=redis, token=payload):
        log.info("退出成功")
        return SuccessResponse(msg="退出成功")
    return ErrorResponse(msg="退出失败")


@AuthRouter.post(
    "/sso-login",
    summary="SSO免验证码登录",
    description="供嵌入场景使用的免验证码登录",
    response_model=JWTOutSchema,
)
async def sso_login_controller(
    request: Request,
    redis: Annotated[Redis | None, Depends(redis_getter)],
    body: SSOLoginSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    """
    SSO免验证码登录
    供外部系统嵌入场景使用，跳过验证码校验

    参数:
    - request (Request): FastAPI请求对象
    - redis (Redis): Redis客户端对象
    - body (SSOLoginSchema): 登录数据（用户名、密码）
    - db (AsyncSession): 数据库会话对象

    返回:
    - JSONResponse: 包含访问令牌的响应

    异常:
    - CustomException: 认证失败时抛出异常。
    """
    # 频率限制检查
    if settings.SSO_RATE_LIMIT_ENABLE:
        client_ip = request.client.host if request.client else "unknown"
        rate_key = f"{RedisInitKeyConfig.SSO_RATE_LIMIT.key}:{client_ip}"
        redis_curd = RedisCURD(redis)
        count = await redis_curd.incr(rate_key)
        if count == 1:
            await redis_curd.expire(rate_key, settings.SSO_RATE_LIMIT_WINDOW_SECONDS)
        if count > settings.SSO_RATE_LIMIT_MAX_ATTEMPTS:
            log.warning(f"SSO登录频率限制触发: IP={client_ip}, count={count}")
            raise CustomException(
                msg=f"登录尝试过于频繁，请{settings.SSO_RATE_LIMIT_WINDOW_SECONDS}秒后重试",
                code=10429, status_code=429,
            )

    # Referer/Origin 校验（可选但推荐）
    if settings.SSO_ALLOWED_ORIGINS:
        origin = request.headers.get("origin") or request.headers.get("referer", "")
        if origin and not any(origin.startswith(allowed) for allowed in settings.SSO_ALLOWED_ORIGINS):
            log.warning(f"SSO登录来源校验失败: origin={origin}")
            raise CustomException(msg="不被允许的请求来源", code=10403, status_code=403)

    login_token = await LoginService.sso_login_service(
        request=request, redis=redis, db=db,
        username=body.username, password=body.password,
        login_type=body.login_type,
    )

    log.info(f"SSO用户{body.username}登录成功")
    return SuccessResponse(data=login_token.model_dump(), msg="登录成功")


@AuthRouter.get(
    "/permissions/list",
    summary="获取当前用户权限列表",
    description="返回当前用户的所有权限标识和角色名称，供外部系统用于本地权限校验",
    response_model=UserPermissionsOutSchema,
)
async def get_user_permissions_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
) -> JSONResponse:
    """
    获取当前用户的完整权限列表

    参数:
    - auth (AuthSchema): 认证信息对象（由JWT Token解析得到）

    返回:
    - UserPermissionsOutSchema: 包含用户名、昵称、权限标识列表、角色名称列表

    供外部系统在登录后调用，获取用户权限并缓存到本地做权限控制
    """
    permissions = _get_user_permissions(auth)
    roles = [
        role.name for role in (auth.user.roles or [])
        if role.status == "0"
    ]
    return SuccessResponse(data=UserPermissionsOutSchema(
        username=auth.user.username if auth.user else "",
        name=auth.user.name if auth.user else "",
        permissions=sorted(permissions),
        roles=roles,
    ).model_dump(), msg="获取权限列表成功")


@AuthRouter.get(
    "/permissions/check",
    summary="校验当前用户权限",
    description="校验当前用户是否拥有指定权限标识",
    response_model=CheckPermissionOutSchema,
)
async def check_permission_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    permission: str = Query(..., min_length=1, description="要校验的权限标识，如 module_system:oauth:query"),
) -> JSONResponse:
    """
    校验当前用户是否拥有指定权限

    参数:
    - auth (AuthSchema): 认证信息对象（由JWT Token解析得到）
    - permission (str): 要校验的权限标识

    返回:
    - CheckPermissionOutSchema: 包含 has_permission 布尔值

    供外部系统在用户操作前校验是否有权限执行
    """
    # 超级管理员拥有所有权限
    if auth.user and auth.user.is_superuser:
        return SuccessResponse(data=CheckPermissionOutSchema(
            has_permission=True
        ).model_dump(), msg="权限校验成功")

    permissions = _get_user_permissions(auth)
    has_permission = permission in permissions
    return SuccessResponse(data=CheckPermissionOutSchema(
        has_permission=has_permission
    ).model_dump(), msg="权限校验成功")


@AuthRouter.get(
    "/login-security",
    summary="获取登录安全状态",
    description="返回登录失败锁定策略与当前处于锁定期的账号，供系统设置页展示",
    response_model=LoginSecurityOutSchema,
)
async def get_login_security_controller(
    redis: Annotated[Redis | None, Depends(redis_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:user:query"]))],
) -> JSONResponse:
    """
    获取登录失败锁定策略与当前锁定账号

    参数:
    - redis (Redis | None): Redis客户端对象
    - auth (AuthSchema): 认证信息模型

    返回:
    - LoginSecurityOutSchema: 策略 + 锁定账号列表
    """
    policy = await login_lock_policy()
    accounts = await list_locked_accounts(redis)
    return SuccessResponse(data=LoginSecurityOutSchema(
        enabled=policy["enabled"],
        max_fail_attempts=policy["max_fail_attempts"],
        lock_minutes=policy["lock_minutes"],
        redis_available=redis is not None,
        locked_accounts=accounts,
    ).model_dump(), msg="获取登录安全状态成功")


@AuthRouter.delete(
    "/login-security/lock/{username}",
    summary="解除账号登录锁定",
    description="清除指定账号的失败计数与锁定标记，使其可以立即重新登录",
    response_model=LoginLockReleaseOutSchema,
)
async def release_login_lock_controller(
    username: Annotated[str, Path(description="用户名")],
    redis: Annotated[Redis | None, Depends(redis_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:user:update"]))],
) -> JSONResponse:
    """
    手动解除某个账号的登录锁定

    参数:
    - username (str): 用户名
    - redis (Redis | None): Redis客户端对象
    - auth (AuthSchema): 认证信息模型

    返回:
    - LoginLockReleaseOutSchema: 是否确实解除了锁定
    """
    released = await release_login_lock(redis, username)
    log.info(f"🔓 {auth.user.username if auth.user else ''} 解除账号 {username} 的登录锁定: {released}")
    return SuccessResponse(data=LoginLockReleaseOutSchema(
        username=username,
        released=bool(released),
    ).model_dump(), msg="解除锁定成功")
