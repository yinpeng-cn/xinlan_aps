"""
调用方应用/Token管理接口 - 规范第8节

接口：
  GET    /caller-apps               - 查询应用列表（分页）
  POST   /caller-apps               - 创建应用（返回一次明文Token）
  PUT    /caller-apps/{id}          - 修改应用
  POST   /caller-apps/{id}/reset-token - 重置Token
  PUT    /caller-apps/{id}/enable   - 启用
  PUT    /caller-apps/{id}/disable  - 停用
"""

from typing import Annotated

from datetime import datetime

from fastapi import APIRouter, Depends, Path, Query
from fastapi.responses import JSONResponse

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import SuccessResponse
from app.core.dependencies import AuthPermission
from app.core.router_class import OperationLogRoute
from app.cloud_ai.models import AiCallerApp
from app.cloud_ai.schemas import CallerAppCreate, CallerAppUpdate
from app.cloud_ai import repository, token_service

CallerAppRouter = APIRouter(route_class=OperationLogRoute, prefix="/caller-apps", tags=["调用方应用"])


@CallerAppRouter.get("", summary="查询调用方应用列表")
async def list_caller_apps(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:caller_app:view"]))],
    page_no: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    name: str = Query(default="", description="应用名称(模糊)"),
) -> JSONResponse:
    filters = []
    if name:
        filters.append(AiCallerApp.app_name.ilike(f"%{name}%"))
    data = await repository.page_list(auth.db, AiCallerApp, page_no, page_size, filters=filters)
    return SuccessResponse(data=data, msg="查询成功")


@CallerAppRouter.post("", summary="创建调用方应用（返回一次明文Token）")
async def create_caller_app(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:caller_app:create"]))],
    body: CallerAppCreate,
) -> JSONResponse:
    raw_token = token_service.generate_raw_token()
    token_hash = token_service.hash_token(raw_token)
    token_prefix = token_service.get_token_prefix(raw_token)

    data = body.model_dump(exclude={"id"})
    if isinstance(data.get("expire_time"), datetime) and data["expire_time"].tzinfo is not None:
        data["expire_time"] = data["expire_time"].replace(tzinfo=None)

    obj = AiCallerApp(
        **data,
        token_hash=token_hash,
        token_prefix=token_prefix,
    )
    obj = await repository.create(auth.db, obj)
    return SuccessResponse(data={
        "app": repository._row_to_dict(obj),
        "raw_token": raw_token,
    }, msg="创建成功，请立即保存Token（仅此一次）")


@CallerAppRouter.put("/{row_id}", summary="修改调用方应用")
async def update_caller_app(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:caller_app:update"]))],
    row_id: Annotated[int, Path(ge=1)],
    body: CallerAppUpdate,
) -> JSONResponse:
    data = body.model_dump(exclude_none=True)
    if isinstance(data.get("expire_time"), datetime) and data["expire_time"].tzinfo is not None:
        data["expire_time"] = data["expire_time"].replace(tzinfo=None)
    obj = await repository.get_by_id(auth.db, AiCallerApp, row_id)
    if not obj:
        return SuccessResponse(data=None, msg="应用不存在")
    obj = await repository.update(auth.db, obj, data)
    return SuccessResponse(data=repository._row_to_dict(obj), msg="更新成功")


@CallerAppRouter.post("/{row_id}/reset-token", summary="重置Token")
async def reset_caller_app_token(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:caller_app:reset_token"]))],
    row_id: Annotated[int, Path(ge=1)],
) -> JSONResponse:
    obj = await repository.get_by_id(auth.db, AiCallerApp, row_id)
    if not obj:
        return SuccessResponse(data=None, msg="应用不存在")
    raw_token = token_service.generate_raw_token()
    token_hash = token_service.hash_token(raw_token)
    token_prefix = token_service.get_token_prefix(raw_token)
    await repository.update(auth.db, obj, {"token_hash": token_hash, "token_prefix": token_prefix})
    return SuccessResponse(data={"app_id": obj.app_id, "raw_token": raw_token}, msg="Token已重置")


@CallerAppRouter.put("/{row_id}/enable", summary="启用调用方应用")
async def enable_caller_app(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:caller_app:update"]))],
    row_id: Annotated[int, Path(ge=1)],
) -> JSONResponse:
    obj = await repository.get_by_id(auth.db, AiCallerApp, row_id)
    if obj:
        await repository.update(auth.db, obj, {"enabled": True})
    return SuccessResponse(msg="操作成功")


@CallerAppRouter.put("/{row_id}/disable", summary="停用调用方应用")
async def disable_caller_app(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:caller_app:update"]))],
    row_id: Annotated[int, Path(ge=1)],
) -> JSONResponse:
    obj = await repository.get_by_id(auth.db, AiCallerApp, row_id)
    if obj:
        await repository.update(auth.db, obj, {"enabled": False})
    return SuccessResponse(msg="操作成功")


@CallerAppRouter.delete("/{row_id}", summary="删除调用方应用")
async def delete_caller_app(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:caller_app:update"]))],
    row_id: Annotated[int, Path(ge=1)],
) -> JSONResponse:
    obj = await repository.get_by_id(auth.db, AiCallerApp, row_id)
    if obj:
        await repository.soft_delete(auth.db, obj)
    return SuccessResponse(msg="删除成功")
