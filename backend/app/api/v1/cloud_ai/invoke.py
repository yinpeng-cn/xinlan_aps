"""
统一AI调用接口 - 规范第7、8节

接口：
  POST /invoke - 统一AI调用

请求头支持两种认证方式：
  - Authorization: Bearer <jwt>   （后台登录用户）
  - X-AI-Token: <token>           （外部应用调用）
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.auth.schema import AuthSchema
from app.cloud_ai.schemas import InvokeRequest
from app.cloud_ai.invoke_service import invoke_model
from app.common.response import SuccessResponse
from app.core.dependencies import db_getter

InvokeRouter = APIRouter(prefix="/invoke", tags=["AI统一调用"])


async def optional_current_user(
    request: Request,
    db: AsyncSession = Depends(db_getter),
) -> AuthSchema | None:
    """
    可选的当前用户依赖：有Authorization头则解析JWT用户，没有则返回None（走X-AI-Token）。
    """
    auth_header = request.headers.get("Authorization", "")
    if not auth_header:
        return None
    try:
        from app.core.security import decode_access_token, OAuth2Schema
        from app.core.logger import log
        token = await OAuth2Schema(request)
        if not token:
            log.warning("[optional_current_user] OAuth2Schema returned None")
            return None
        # 复用 get_current_user 的大部分逻辑，但返回可选值
        from app.api.v1.module_system.user.crud import UserCRUD
        from app.common.enums import RedisInitKeyConfig
        from app.core.redis_crud import RedisCURD
        from app.core.logger import log
        from app.api.v1.module_system.role.crud import RoleCRUD
        from app.api.v1.module_system.role.model import RoleMenusModel
        from app.api.v1.module_system.user.model import UserRolesModel, UserPositionsModel
        from app.api.v1.module_system.position.crud import PositionCRUD
        from sqlalchemy import select
        import json

        if token.startswith("Bearer"):
            token = token.split(" ")[1]

        payload = decode_access_token(token)
        if not payload or not hasattr(payload, "is_refresh") or payload.is_refresh:
            log.warning("[optional_current_user] payload invalid or is_refresh=True")
            return None

        redis = getattr(request.app.state, "redis", None)
        user_info = json.loads(payload.sub)
        session_id = user_info.get("session_id")
        if not session_id:
            log.warning("[optional_current_user] no session_id in sub")
            return None

        online_ok = await RedisCURD(redis).exists(
            key=f"{RedisInitKeyConfig.ACCESS_TOKEN.key}:{session_id}"
        )
        if not online_ok:
            log.warning(f"[optional_current_user] session not found in cache: {RedisInitKeyConfig.ACCESS_TOKEN.key}:{session_id}")
            return None

        temp_auth = AuthSchema(db=db, check_data_scope=False)
        username = user_info.get("user_name")
        if not username:
            log.warning("[optional_current_user] no user_name in sub")
            return None

        user = await UserCRUD(temp_auth).get_by_username_crud(username=username)
        if not user or user.status == "1":
            log.warning(f"[optional_current_user] user not found or disabled: {username}")
            return None

        # 查询角色
        user_roles_result = await db.execute(
            select(UserRolesModel.role_id).where(UserRolesModel.user_id == user.id)
        )
        role_ids = [row[0] for row in user_roles_result.fetchall()]
        if role_ids:
            roles = await RoleCRUD(temp_auth).get_list_crud(search={"id": ("in", role_ids)})
            user.roles = [role for role in roles if role and role.status == "0"]
        else:
            user.roles = []

        # 查询岗位
        user_positions_result = await db.execute(
            select(UserPositionsModel.position_id).where(UserPositionsModel.user_id == user.id)
        )
        position_ids = [row[0] for row in user_positions_result.fetchall()]
        if position_ids:
            positions = await PositionCRUD(temp_auth).get_list_crud(search={"id": ("in", position_ids)})
            user.positions = [pos for pos in positions if pos and pos.status == "0"]
        else:
            user.positions = []

        request.scope["user_id"] = user.id
        request.scope["user_username"] = user.username

        auth = AuthSchema(db=db, user=user, tenant_id=user.tenant_id)
        return auth
    except Exception as e:
        log.warning(f"[optional_current_user] exception: {e!s}")
        return None


@InvokeRouter.post("", summary="统一AI调用接口")
async def invoke(
    request: Request,
    body: InvokeRequest,
    db: AsyncSession = Depends(db_getter),
    current_user: AuthSchema | None = Depends(optional_current_user),
) -> JSONResponse:
    """
    统一AI调用接口

    - 请求头 X-AI-Token: 外部应用Token调用（规则B）
    - 请求头 Authorization: Bearer + JWT（规则A，登录用户调用）
    """
    result = await invoke_model(
        db=db,
        request=request,
        body=body,
        current_user=current_user,
    )
    if result.code != 0:
        return JSONResponse(status_code=400, content=result.model_dump())
    return SuccessResponse(data=result.model_dump(), msg="调用成功")
