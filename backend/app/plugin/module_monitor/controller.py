from typing import Annotated

from fastapi import APIRouter, Depends, Path
from fastapi.responses import JSONResponse

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import SuccessResponse
from app.core.dependencies import AuthPermission
from app.core.logger import log
from app.core.router_class import OperationLogRoute

from .service import MonitorService

MonitorRouter = APIRouter(route_class=OperationLogRoute, tags=["实时监控"])


@MonitorRouter.get(
    "/realtime/{production_line_id}",
    summary="实时工艺识别",
    description="获取产线实时工艺识别结果",
)
async def get_realtime_process_controller(
    production_line_id: Annotated[str, Path(description="产线ID", max_length=32)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:monitor:realtime"]))],
) -> JSONResponse:
    """
    实时工艺识别接口

    参数:
    - production_line_id (str): 产线ID
    - auth (AuthSchema): 认证信息

    返回:
    - JSONResponse: 实时工艺识别结果
    """
    result = await MonitorService.get_realtime_process_service(
        auth=auth, production_line_id=production_line_id
    )
    log.info(f"实时工艺识别查询成功: {production_line_id}")
    return SuccessResponse(data=result, msg="获取实时工艺识别成功")


@MonitorRouter.get(
    "/overview",
    summary="产线状态概览",
    description="获取所有产线的状态汇总信息",
)
async def get_overview_controller(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:monitor:overview"]))],
) -> JSONResponse:
    """
    产线状态概览接口

    参数:
    - auth (AuthSchema): 认证信息

    返回:
    - JSONResponse: 产线状态概览
    """
    result = await MonitorService.get_overview_service(auth=auth)
    log.info("产线状态概览查询成功")
    return SuccessResponse(data=result, msg="获取产线状态概览成功")
