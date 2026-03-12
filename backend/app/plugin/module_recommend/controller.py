from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import SuccessResponse
from app.core.dependencies import AuthPermission
from app.core.logger import log
from app.core.router_class import OperationLogRoute

from .schema import CompareRequestSchema
from .service import RecommendService

RecommendRouter = APIRouter(route_class=OperationLogRoute, tags=["工艺推荐"])


@RecommendRouter.get(
    "/optimal",
    summary="最优工艺推荐",
    description="根据规格自动检索并推荐最优工艺",
)
async def get_optimal_recommendation_controller(
    spec_height: Annotated[float, Query(description="毛高规格(mm)")],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:recommend:query"]))],
    spec_weight: Annotated[float | None, Query(description="克重规格")] = None,
    top_n: Annotated[int, Query(description="返回数量", ge=1, le=10)] = 3,
) -> JSONResponse:
    """
    最优工艺推荐接口

    参数:
    - spec_height (float): 毛高规格(mm)
    - spec_weight (float | None): 克重规格
    - top_n (int): 返回数量，默认3
    - auth (AuthSchema): 认证信息

    返回:
    - JSONResponse: 推荐结果
    """
    result = await RecommendService.get_optimal_recommendation_service(
        auth=auth, spec_height=spec_height, spec_weight=spec_weight, top_n=top_n
    )
    log.info(f"最优工艺推荐成功: spec_height={spec_height}")
    return SuccessResponse(data=result, msg="获取最优工艺推荐成功")


@RecommendRouter.post(
    "/compare",
    summary="工艺对比",
    description="对多个工艺进行能效对比分析",
)
async def compare_processes_controller(
    data: CompareRequestSchema,
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:recommend:compare"]))],
) -> JSONResponse:
    """
    工艺对比接口

    参数:
    - data (CompareRequestSchema): 对比请求数据
    - auth (AuthSchema): 认证信息

    返回:
    - JSONResponse: 对比结果
    """
    result = await RecommendService.compare_processes_service(auth=auth, data=data)
    log.info(f"工艺对比成功: {data.process_codes}")
    return SuccessResponse(data=result, msg="工艺对比成功")
