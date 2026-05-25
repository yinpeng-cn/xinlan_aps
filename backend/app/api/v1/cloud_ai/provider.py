"""
模型供应商管理接口 - 规范第8节

接口：
  GET    /providers           - 查询供应商列表（分页）
  GET    /providers/{id}      - 查询供应商详情
  POST   /providers           - 新增供应商
  PUT    /providers/{id}      - 修改供应商
  DELETE /providers/{id}      - 删除供应商（软删除）
  PUT    /providers/{id}/enable  - 启用
  PUT    /providers/{id}/disable - 停用
"""

from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, Path, Query
from fastapi.responses import JSONResponse

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import SuccessResponse
from app.core.dependencies import AuthPermission
from app.core.router_class import OperationLogRoute
from app.cloud_ai.models import AiModelProvider
from app.cloud_ai.schemas import ProviderCreate, ProviderUpdate
from app.cloud_ai import repository

ProviderRouter = APIRouter(route_class=OperationLogRoute, prefix="/providers", tags=["AI模型供应商"])


@ProviderRouter.get("", summary="查询供应商列表")
async def list_providers(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:provider:query"]))],
    page_no: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    name: str = Query(default="", description="供应商名称(模糊)"),
    provider_type: str = Query(default="", description="供应商类型(local/cloud)"),
) -> JSONResponse:
    filters = []
    if name:
        filters.append(AiModelProvider.provider_name.ilike(f"%{name}%"))
    if provider_type:
        filters.append(AiModelProvider.provider_type == provider_type)
    data = await repository.page_list(auth.db, AiModelProvider, page_no, page_size, filters=filters, auth=auth)
    return SuccessResponse(data=data, msg="查询成功")


@ProviderRouter.get("/{row_id}", summary="查询供应商详情")
async def get_provider(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:provider:query"]))],
    row_id: Annotated[int, Path(ge=1)],
) -> JSONResponse:
    obj = await repository.get_by_id(auth.db, AiModelProvider, row_id, auth=auth)
    return SuccessResponse(data=repository._row_to_dict(obj) if obj else None, msg="查询成功")


@ProviderRouter.post("", summary="新增供应商")
async def create_provider(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:provider:create"]))],
    body: ProviderCreate,
) -> JSONResponse:
    data = body.model_dump()
    data["provider_code"] = data.get("provider_code") or f"provider_{uuid4().hex[:12]}"
    obj = AiModelProvider(**data)
    obj = await repository.create(auth.db, obj)
    return SuccessResponse(data=repository._row_to_dict(obj), msg="创建成功")


@ProviderRouter.put("/{row_id}", summary="修改供应商")
async def update_provider(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:provider:update"]))],
    row_id: Annotated[int, Path(ge=1)],
    body: ProviderUpdate,
) -> JSONResponse:
    obj = await repository.get_by_id(auth.db, AiModelProvider, row_id, auth=auth)
    if not obj:
        return SuccessResponse(data=None, msg="供应商不存在")
    obj = await repository.update(auth.db, obj, body.model_dump(exclude_none=True))
    return SuccessResponse(data=repository._row_to_dict(obj), msg="更新成功")


@ProviderRouter.delete("/{row_id}", summary="删除供应商")
async def delete_provider(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:provider:delete"]))],
    row_id: Annotated[int, Path(ge=1)],
) -> JSONResponse:
    obj = await repository.get_by_id(auth.db, AiModelProvider, row_id)
    if obj:
        await repository.soft_delete(auth.db, obj)
    return SuccessResponse(msg="删除成功")


@ProviderRouter.put("/{row_id}/enable", summary="启用供应商")
async def enable_provider(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:provider:update"]))],
    row_id: Annotated[int, Path(ge=1)],
) -> JSONResponse:
    obj = await repository.get_by_id(auth.db, AiModelProvider, row_id)
    if obj:
        await repository.update(auth.db, obj, {"enabled": True})
    return SuccessResponse(msg="操作成功")


@ProviderRouter.put("/{row_id}/disable", summary="停用供应商")
async def disable_provider(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:provider:update"]))],
    row_id: Annotated[int, Path(ge=1)],
) -> JSONResponse:
    obj = await repository.get_by_id(auth.db, AiModelProvider, row_id)
    if obj:
        await repository.update(auth.db, obj, {"enabled": False})
    return SuccessResponse(msg="操作成功")
