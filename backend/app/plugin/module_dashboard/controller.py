from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from fastapi.responses import JSONResponse

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import SuccessResponse
from app.core.dependencies import AuthPermission
from app.core.logger import log
from app.core.router_class import OperationLogRoute

from .service import DashboardService

DashboardRouter = APIRouter(route_class=OperationLogRoute, tags=["可视化看板"])


@DashboardRouter.get(
    "/efficiency",
    summary="能效看板数据",
    description="获取能效看板汇总数据、Top工艺列表、趋势数据",
)
async def get_efficiency_dashboard_controller(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:dashboard:efficiency"]))],
    spec_height: Annotated[float | None, Query(description="毛高规格筛选")] = None,
    date_range: Annotated[str, Query(description="日期范围: 7d/30d/90d")] = "30d",
) -> JSONResponse:
    """
    能效看板数据接口

    参数:
    - auth (AuthSchema): 认证信息
    - spec_height (float | None): 毛高规格筛选
    - date_range (str): 日期范围

    返回:
    - JSONResponse: 看板数据
    """
    result = await DashboardService.get_efficiency_dashboard_service(
        auth=auth, spec_height=spec_height, date_range=date_range
    )
    log.info("获取能效看板数据成功")
    return SuccessResponse(data=result, msg="获取能效看板数据成功")


@DashboardRouter.get(
    "/radar/{process_code}",
    summary="雷达图数据",
    description="获取工艺的雷达图数据及行业基准对比",
)
async def get_radar_data_controller(
    process_code: Annotated[str, Path(description="工艺编号", max_length=32)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:dashboard:radar"]))],
) -> JSONResponse:
    """
    雷达图数据接口

    参数:
    - process_code (str): 工艺编号
    - auth (AuthSchema): 认证信息

    返回:
    - JSONResponse: 雷达图数据
    """
    result = await DashboardService.get_radar_data_service(
        auth=auth, process_code=process_code
    )
    log.info(f"获取雷达图数据成功: {process_code}")
    return SuccessResponse(data=result, msg="获取雷达图数据成功")
