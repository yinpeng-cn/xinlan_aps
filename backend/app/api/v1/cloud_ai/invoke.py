"""
统一AI调用接口 - 规范第7、8节

接口：
  POST /invoke        - 统一AI调用（非流式）
  POST /invoke/stream - 统一AI调用（SSE流式）

认证方式：Authorization: Bearer <jwt>
"""

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.auth.schema import AuthSchema
from app.cloud_ai.schemas import InvokeRequest
from app.cloud_ai.invoke_service import invoke_model, invoke_model_stream
from app.common.response import SuccessResponse
from app.core.dependencies import db_getter

InvokeRouter = APIRouter(prefix="/invoke", tags=["AI统一调用"])


async def require_current_user(
    request: Request,
    db: AsyncSession = Depends(db_getter),
) -> AuthSchema:
    """
    轻量级JWT认证：仅校验Token有效性 + 获取用户租户信息，
    跳过角色/岗位/菜单权限查询（AI调用接口不需要这些）。
    """
    from app.core.exceptions import CustomException
    from app.common.response import ResponseSchema
    from app.core.security import decode_access_token, OAuth2Schema
    from app.common.enums import RedisInitKeyConfig
    from app.core.redis_crud import RedisCURD
    from app.api.v1.module_system.user.crud import UserCRUD
    import json

    auth_header = request.headers.get("Authorization", "")
    if not auth_header:
        raise CustomException(msg="缺少 Authorization", data=ResponseSchema(code="AI_AUTH_REQUIRED", msg="缺少 Authorization", data=None))

    token = await OAuth2Schema(request)
    if not token:
        raise CustomException(msg="认证已失效", data=ResponseSchema(code="AI_AUTH_REQUIRED", msg="无法解析Token", data=None))

    if token.startswith("Bearer"):
        token = token.split(" ")[1]

    payload = decode_access_token(token)
    if not payload or not hasattr(payload, "is_refresh") or payload.is_refresh:
        raise CustomException(msg="非法凭证", data=ResponseSchema(code="AI_AUTH_REQUIRED", msg="Token无效", data=None))

    redis = getattr(request.app.state, "redis", None)
    user_info = json.loads(payload.sub)
    session_id = user_info.get("session_id")
    if not session_id:
        raise CustomException(msg="认证已失效", data=ResponseSchema(code="AI_AUTH_REQUIRED", msg="无效的会话", data=None))

    online_ok = await RedisCURD(redis).exists(
        key=f"{RedisInitKeyConfig.ACCESS_TOKEN.key}:{session_id}"
    )
    if not online_ok:
        raise CustomException(msg="认证已失效", data=ResponseSchema(code="AI_AUTH_REQUIRED", msg="会话已过期", data=None))

    username = user_info.get("user_name")
    if not username:
        raise CustomException(msg="认证已失效", data=ResponseSchema(code="AI_AUTH_REQUIRED", msg="无法识别用户", data=None))

    temp_auth = AuthSchema(db=db, check_data_scope=False)
    user = await UserCRUD(temp_auth).get_by_username_crud(username=username)
    if not user or user.status == "1":
        raise CustomException(msg="用户不存在或已停用", data=ResponseSchema(code="AI_AUTH_REQUIRED", msg="用户不可用", data=None))

    request.scope["user_id"] = user.id
    request.scope["user_username"] = user.username

    # 轻量返回：仅携带用户ID和租户ID，跳过角色/岗位查询
    auth = AuthSchema(db=db, user=user, tenant_id=user.tenant_id)
    return auth


@InvokeRouter.post("", summary="统一AI调用接口")
async def invoke(
    request: Request,
    body: InvokeRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(db_getter),
    current_user: AuthSchema = Depends(require_current_user),
) -> JSONResponse:
    """
    统一AI调用接口（仅支持JWT认证）
    """
    result = await invoke_model(
        db=db,
        request=request,
        body=body,
        current_user=current_user,
        background_tasks=background_tasks,
    )
    if result.code != 0:
        return JSONResponse(status_code=400, content=result.model_dump())
    return SuccessResponse(data=result.model_dump(), msg="调用成功")


@InvokeRouter.post("/stream", summary="统一AI调用接口(SSE流式)")
async def invoke_stream(
    request: Request,
    body: InvokeRequest,
    db: AsyncSession = Depends(db_getter),
    current_user: AuthSchema = Depends(require_current_user),
) -> StreamingResponse:
    """
    SSE 流式统一AI调用接口
    请求体带上 {"stream": true} 即可使用 SSE 流式响应
    """
    async def sse_generator():
        async for data_line in invoke_model_stream(
            db=db,
            request=request,
            body=body,
            current_user=current_user,
        ):
            yield f"data: {data_line}\n\n"

    return StreamingResponse(
        sse_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
