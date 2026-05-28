"""
模型端点管理接口 - 规范第8节

接口：
  GET    /endpoints           - 查询端点列表（分页）
  GET    /endpoints/{id}      - 查询端点详情
  POST   /endpoints           - 新增端点
  PUT    /endpoints/{id}      - 修改端点
  DELETE /endpoints/{id}      - 删除端点（软删除）
  POST   /endpoints/{id}/test - 测试端点连通性
"""

from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy import select
from fastapi.responses import JSONResponse

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import SuccessResponse
from app.core.dependencies import AuthPermission
from app.core.router_class import OperationLogRoute
from app.cloud_ai.models import AiModelEndpoint
from app.cloud_ai.schemas import EndpointCreate, EndpointUpdate
from app.cloud_ai import repository

EndpointRouter = APIRouter(route_class=OperationLogRoute, prefix="/endpoints", tags=["AI模型端点"])


@EndpointRouter.get("/simple", summary="查询端点简单列表（下拉选择用）")
async def list_endpoints_simple(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:recharge:create"]))],
) -> JSONResponse:
    """供充值页面下拉框使用，仅需充值创建权限"""
    stmt = select(AiModelEndpoint).where(
        AiModelEndpoint.deleted == False,
        AiModelEndpoint.enabled == True,
    ).order_by(AiModelEndpoint.endpoint_name)
    result = await auth.db.execute(stmt)
    rows = result.scalars().all()
    data = [{"endpoint_id": row.endpoint_id, "endpoint_name": row.endpoint_name} for row in rows]
    return SuccessResponse(data=data, msg="查询成功")


@EndpointRouter.get("", summary="查询端点列表")
async def list_endpoints(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:endpoint:query"]))],
    page_no: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    name: str = Query(default="", description="端点名称(模糊)"),
    capability: str = Query(default="", description="模型能力筛选"),
) -> JSONResponse:
    filters = []
    if name:
        filters.append(AiModelEndpoint.endpoint_name.ilike(f"%{name}%"))
    if capability:
        filters.append(AiModelEndpoint.capability == capability)
    data = await repository.page_list(auth.db, AiModelEndpoint, page_no, page_size, filters=filters, auth=auth)
    return SuccessResponse(data=data, msg="查询成功")


@EndpointRouter.get("/{row_id}", summary="查询端点详情")
async def get_endpoint(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:endpoint:query"]))],
    row_id: Annotated[int, Path(ge=1)],
) -> JSONResponse:
    obj = await repository.get_by_id(auth.db, AiModelEndpoint, row_id, auth=auth)
    return SuccessResponse(data=repository._row_to_dict(obj) if obj else None, msg="查询成功")


@EndpointRouter.post("", summary="新增端点")
async def create_endpoint(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:endpoint:create"]))],
    body: EndpointCreate,
) -> JSONResponse:
    data = body.model_dump()
    capability = data.get("capability") or "custom"
    data["endpoint_code"] = data.get("endpoint_code") or f"endpoint_{capability}_{uuid4().hex[:8]}"
    data["model_code"] = data.get("model_code") or f"model_{capability}_{uuid4().hex[:8]}"
    obj = AiModelEndpoint(**data)
    obj = await repository.create(auth.db, obj)
    return SuccessResponse(data=repository._row_to_dict(obj), msg="创建成功")


@EndpointRouter.put("/{row_id}", summary="修改端点")
async def update_endpoint(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:endpoint:update"]))],
    row_id: Annotated[int, Path(ge=1)],
    body: EndpointUpdate,
) -> JSONResponse:
    obj = await repository.get_by_id(auth.db, AiModelEndpoint, row_id, auth=auth)
    if not obj:
        return SuccessResponse(data=None, msg="端点不存在")
    obj = await repository.update(auth.db, obj, body.model_dump())
    return SuccessResponse(data=repository._row_to_dict(obj), msg="更新成功")


@EndpointRouter.delete("/{row_id}", summary="删除端点")
async def delete_endpoint(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:endpoint:delete"]))],
    row_id: Annotated[int, Path(ge=1)],
) -> JSONResponse:
    obj = await repository.get_by_id(auth.db, AiModelEndpoint, row_id, auth=auth)
    if obj:
        await repository.soft_delete(auth.db, obj)
    return SuccessResponse(msg="删除成功")


@EndpointRouter.post("/{row_id}/test", summary="测试端点连通性")
async def test_endpoint(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["cloud_ai:endpoint:test"]))],
    row_id: Annotated[int, Path(ge=1)],
) -> JSONResponse:
    obj = await repository.get_by_id(auth.db, AiModelEndpoint, row_id, auth=auth)
    if not obj:
        return SuccessResponse(data=None, msg="端点不存在")
    return SuccessResponse(data={"endpoint_code": obj.endpoint_code, "message": "端点信息已获取，连通性测试需在部署环境中执行"}, msg="查询成功")
