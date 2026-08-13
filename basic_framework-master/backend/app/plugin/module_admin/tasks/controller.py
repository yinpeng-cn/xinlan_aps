from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import SuccessResponse
from app.core.dependencies import AuthPermission
from app.core.router_class import OperationLogRoute
from app.plugin.module_admin.common import list_rows

from .model import AsyncTaskModel

TaskRouter = APIRouter(route_class=OperationLogRoute, prefix="/tasks", tags=["任务中心"])


@TaskRouter.get("/list", summary="任务列表")
async def list_tasks(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:task:query"]))],
    page_no: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> JSONResponse:
    data = await list_rows(auth, AsyncTaskModel, page_no, page_size)
    return SuccessResponse(data=data, msg="查询任务成功")
