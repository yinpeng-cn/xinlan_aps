from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import SuccessResponse
from app.core.dependencies import AuthPermission
from app.core.router_class import OperationLogRoute
from app.plugin.module_admin.common import list_rows

from .model import PackageRegistryModel

PackageRouter = APIRouter(route_class=OperationLogRoute, prefix="/registry", tags=["定制包管理"])


@PackageRouter.get("/list", summary="定制包列表")
async def list_packages(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["package:registry:view"]))],
    page_no: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> JSONResponse:
    data = await list_rows(auth, PackageRegistryModel, page_no, page_size)
    return SuccessResponse(data=data, msg="查询定制包成功")
