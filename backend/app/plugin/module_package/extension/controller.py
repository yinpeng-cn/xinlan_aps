from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import SuccessResponse
from app.core.dependencies import AuthPermission
from app.core.router_class import OperationLogRoute
from app.plugin.module_admin.common import list_rows

from .model import ExtensionImplementationModel, ExtensionPointModel

ExtensionRouter = APIRouter(route_class=OperationLogRoute, prefix="/extension", tags=["扩展点管理"])


@ExtensionRouter.get("/points", summary="扩展点列表")
async def list_extension_points(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["package:registry:view"]))],
    page_no: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> JSONResponse:
    data = await list_rows(auth, ExtensionPointModel, page_no, page_size)
    return SuccessResponse(data=data, msg="查询扩展点成功")


@ExtensionRouter.get("/implementations", summary="扩展实现列表")
async def list_extension_impls(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["package:registry:view"]))],
    page_no: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> JSONResponse:
    data = await list_rows(auth, ExtensionImplementationModel, page_no, page_size)
    return SuccessResponse(data=data, msg="查询扩展实现成功")
