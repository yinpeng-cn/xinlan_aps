"""
租户模型配置管理接口 - 规范第8节

接口：
  GET    /tenant-model-configs           - 查询配置列表（分页）
  POST   /tenant-model-configs           - 新增配置
  PUT    /tenant-model-configs/{id}      - 修改配置
  PUT    /tenant-model-configs/{id}/enable  - 启用
  PUT    /tenant-model-configs/{id}/disable - 停用
"""

from typing import Annotated

from datetime import datetime

from fastapi import APIRouter, Depends, Path, Query
from fastapi.responses import JSONResponse

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import SuccessResponse
from app.core.dependencies import AuthPermission
from app.core.router_class import OperationLogRoute
from app.cloud_ai.models import AiModelEndpoint, AiTenantModelConfig
from app.cloud_ai.schemas import TenantModelConfigCreate, TenantModelConfigUpdate
from app.cloud_ai import repository

TenantModelRouter = APIRouter(route_class=OperationLogRoute, prefix="/tenant-model-configs", tags=["租户模型配置"])


@TenantModelRouter.get("", summary="查询租户模型配置列表")
async def list_tenant_configs(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:tenant-model-config:query"]))],
    page_no: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    tenant_id: str = Query(default="", description="租户ID，对应sys_tenant.tenant_id"),
    function_code: str = Query(default="", description="功能编码"),
) -> JSONResponse:
    filters = []
    if tenant_id:
        filters.append(AiTenantModelConfig.tenant_id == tenant_id)
    if function_code:
        filters.append(AiTenantModelConfig.function_code == function_code)
    data = await repository.page_list(auth.db, AiTenantModelConfig, page_no, page_size, filters=filters, auth=auth)
    return SuccessResponse(data=data, msg="查询成功")


@TenantModelRouter.post("", summary="新增租户模型配置")
async def create_tenant_config(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:tenant_model:create"]))],
    body: TenantModelConfigCreate,
) -> JSONResponse:
    data = body.model_dump()
    # PostgreSQL TIMESTAMP WITHOUT TIME ZONE 不支持带时区的 datetime
    for field in ("start_time", "expire_time"):
        if isinstance(data.get(field), datetime) and data[field].tzinfo is not None:
            data[field] = data[field].replace(tzinfo=None)
    if not data.get("function_code"):
        endpoint = await repository.get_by_id(auth.db, AiModelEndpoint, data["endpoint_id"], auth=auth)
        data["function_code"] = endpoint.capability if endpoint else f"function_{data['endpoint_id']}"
    obj = AiTenantModelConfig(**data)
    obj = await repository.create(auth.db, obj)
    return SuccessResponse(data=repository._row_to_dict(obj), msg="创建成功")


@TenantModelRouter.put("/{row_id}", summary="修改租户模型配置")
async def update_tenant_config(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:tenant_model:update"]))],
    row_id: Annotated[int, Path(ge=1)],
    body: TenantModelConfigUpdate,
) -> JSONResponse:
    data = body.model_dump(exclude_unset=True)
    for field in ("start_time", "expire_time"):
        if isinstance(data.get(field), datetime) and data[field].tzinfo is not None:
            data[field] = data[field].replace(tzinfo=None)
    obj = await repository.get_by_id(auth.db, AiTenantModelConfig, row_id, auth=auth)
    if not obj:
        return SuccessResponse(data=None, msg="配置不存在")
    obj = await repository.update(auth.db, obj, data)
    return SuccessResponse(data=repository._row_to_dict(obj), msg="更新成功")


@TenantModelRouter.put("/{row_id}/enable", summary="启用租户模型配置")
async def enable_tenant_config(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:tenant_model:update"]))],
    row_id: Annotated[int, Path(ge=1)],
) -> JSONResponse:
    obj = await repository.get_by_id(auth.db, AiTenantModelConfig, row_id, auth=auth)
    if obj:
        await repository.update(auth.db, obj, {"enabled": True})
    return SuccessResponse(msg="操作成功")


@TenantModelRouter.put("/{row_id}/disable", summary="停用租户模型配置")
async def disable_tenant_config(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:tenant_model:update"]))],
    row_id: Annotated[int, Path(ge=1)],
) -> JSONResponse:
    obj = await repository.get_by_id(auth.db, AiTenantModelConfig, row_id, auth=auth)
    if obj:
        await repository.update(auth.db, obj, {"enabled": False})
    return SuccessResponse(msg="操作成功")


@TenantModelRouter.delete("/{row_id}", summary="删除租户模型配置")
async def delete_tenant_config(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:tenant_model:update"]))],
    row_id: Annotated[int, Path(ge=1)],
) -> JSONResponse:
    obj = await repository.get_by_id(auth.db, AiTenantModelConfig, row_id, auth=auth)
    if obj:
        await repository.soft_delete(auth.db, obj)
    return SuccessResponse(msg="删除成功")
