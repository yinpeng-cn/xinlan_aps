"""
cloud_ai 外部认证接口 - 为API调用方提供JWT令牌获取

接口：
  POST /cloud-ai/auth/token - 获取JWT令牌（JSON格式，无需验证码）
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from redis.asyncio.client import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.auth.schema import AuthSchema
from app.api.v1.module_system.auth.service import LoginService
from app.api.v1.module_system.user.crud import UserCRUD
from app.common.response import SuccessResponse
from app.core.dependencies import db_getter, redis_getter
from app.core.exceptions import CustomException
from app.utils.hash_bcrpy_util import PwdUtil

CloudAiAuthRouter = APIRouter(prefix="/auth", tags=["AI外部认证"])


class CloudAiLoginBody(BaseModel):
    """外部登录请求体"""
    username: str = Field(..., min_length=1, description="用户名")
    password: str = Field(..., min_length=1, description="密码")


@CloudAiAuthRouter.post("/token", summary="获取JWT令牌（外部调用用）")
async def cloud_ai_get_token(
    request: Request,
    body: CloudAiLoginBody,
    db: Annotated[AsyncSession, Depends(db_getter)],
    redis: Annotated[Redis | None, Depends(redis_getter)],
) -> JSONResponse:
    """
    外部API调用获取JWT令牌

    - 接收JSON格式的用户名和密码
    - 不需要验证码
    - 由后端自动获取用户所属租户
    - 返回 access_token + refresh_token

    使用方式：
      1. 调用此接口获取 token
      2. 在请求头中添加 Authorization: Bearer <access_token>
    """
    # 创建临时认证上下文查询用户（不校验数据权限）
    temp_auth = AuthSchema(db=db, check_data_scope=False)
    user = await UserCRUD(temp_auth).get_by_username_crud(username=body.username)

    if not user:
        raise CustomException(msg="用户不存在")

    if not PwdUtil.verify_password(
        plain_password=body.password, password_hash=user.password
    ):
        raise CustomException(msg="账号或密码错误")

    if user.status == "1":
        raise CustomException(msg="用户已被停用")

    # 认证通过，使用用户所属租户创建token（设置登录类型为"API调用"）
    login_type = "API调用"
    token = await LoginService.create_token_service(
        request=request,
        redis=redis,
        user=user,
        login_type=login_type,
    )

    return SuccessResponse(data={
        "access_token": token.access_token,
        "token_type": token.token_type,
        "expires_in": token.expires_in,
    }, msg="登录成功")
