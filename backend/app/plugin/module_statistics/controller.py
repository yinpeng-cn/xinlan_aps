from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import SuccessResponse
from app.core.dependencies import AuthPermission
from app.core.logger import log
from app.core.router_class import OperationLogRoute

from .service import StatisticsService

StatisticsRouter = APIRouter(route_class=OperationLogRoute, tags=["统计分析"])


@StatisticsRouter.get(
    "/process-usage",
    summary="工艺使用统计",
    description="统计指定时间范围内各工艺的使用情况",
)
async def get_process_usage_controller(
    start_date: Annotated[str, Query(description="开始日期 YYYY-MM-DD")],
    end_date: Annotated[str, Query(description="结束日期 YYYY-MM-DD")],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:statistics:usage"]))],
    spec_height: Annotated[float | None, Query(description="毛高规格筛选")] = None,
) -> JSONResponse:
    """
    工艺使用统计接口

    参数:
    - start_date (str): 开始日期
    - end_date (str): 结束日期
    - spec_height (float | None): 毛高规格筛选
    - auth (AuthSchema): 认证信息

    返回:
    - JSONResponse: 使用统计结果
    """
    result = await StatisticsService.get_process_usage_service(
        auth=auth, start_date=start_date, end_date=end_date, spec_height=spec_height
    )
    log.info(f"工艺使用统计查询成功: {start_date} ~ {end_date}")
    return SuccessResponse(data=result, msg="获取工艺使用统计成功")


@StatisticsRouter.get(
    "/energy-trend",
    summary="能效趋势分析",
    description="分析指定规格的能效变化趋势",
)
async def get_energy_trend_controller(
    spec_height: Annotated[float, Query(description="毛高规格(mm)")],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:statistics:trend"]))],
    granularity: Annotated[str, Query(description="统计粒度: day/week/month")] = "month",
    period: Annotated[int, Query(description="统计周期数", ge=1, le=36)] = 12,
) -> JSONResponse:
    """
    能效趋势分析接口

    参数:
    - spec_height (float): 毛高规格(mm)
    - granularity (str): 统计粒度
    - period (int): 统计周期数
    - auth (AuthSchema): 认证信息

    返回:
    - JSONResponse: 趋势分析结果
    """
    result = await StatisticsService.get_energy_trend_service(
        auth=auth, spec_height=spec_height, granularity=granularity, period=period
    )
    log.info(f"能效趋势分析查询成功: spec_height={spec_height}")
    return SuccessResponse(data=result, msg="获取能效趋势分析成功")
