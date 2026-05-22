from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import SuccessResponse
from app.core.dependencies import AuthPermission
from app.core.router_class import OperationLogRoute
from app.plugin.module_admin.common import list_rows

from .model import AlertEventModel

AlertRouter = APIRouter(route_class=OperationLogRoute, prefix="/alert", tags=["告警事件"])


@AlertRouter.get("/list", summary="告警事件列表")
async def list_alerts(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["product:module:view"]))],
    page_no: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> JSONResponse:
    data = await list_rows(auth, AlertEventModel, page_no, page_size)
    return SuccessResponse(data=data, msg="查询告警成功")
