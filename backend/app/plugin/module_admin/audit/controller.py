from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import SuccessResponse
from app.core.dependencies import AuthPermission
from app.core.router_class import OperationLogRoute
from app.plugin.module_admin.common import list_rows

from .model import PlatformAuditLogModel

AuditRouter = APIRouter(route_class=OperationLogRoute, prefix="/audit", tags=["审计日志"])


@AuditRouter.get("/list", summary="审计日志列表")
async def list_audit_logs(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["product:module:view"]))],
    page_no: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> JSONResponse:
    data = await list_rows(auth, PlatformAuditLogModel, page_no, page_size)
    return SuccessResponse(data=data, msg="查询审计日志成功")
