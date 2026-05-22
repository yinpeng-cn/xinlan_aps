from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import SuccessResponse
from app.core.dependencies import AuthPermission
from app.core.router_class import OperationLogRoute
from app.plugin.module_admin.common import list_rows

from .model import ProductModuleModel, ProjectInstanceModel, TenantModuleAuthModel

ProductModuleRouter = APIRouter(
    route_class=OperationLogRoute, prefix="/product-modules", tags=["产品模块管理"]
)


@ProductModuleRouter.get("/list", summary="产品模块列表")
async def list_product_modules(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["product:module:view"]))],
    page_no: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> JSONResponse:
    data = await list_rows(auth, ProductModuleModel, page_no, page_size)
    return SuccessResponse(data=data, msg="查询产品模块成功")


@ProductModuleRouter.get("/projects", summary="产品项目实例列表")
async def list_project_instances(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["product:module:view"]))],
    page_no: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> JSONResponse:
    data = await list_rows(auth, ProjectInstanceModel, page_no, page_size)
    return SuccessResponse(data=data, msg="查询项目实例成功")


@ProductModuleRouter.get("/tenant-auth", summary="租户产品授权列表")
async def list_tenant_auth(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["product:module:view"]))],
    page_no: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> JSONResponse:
    data = await list_rows(auth, TenantModuleAuthModel, page_no, page_size)
    return SuccessResponse(data=data, msg="查询租户授权成功")
