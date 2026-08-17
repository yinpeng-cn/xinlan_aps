from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import SuccessResponse
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .schema import ProcessRouteOutSchema, ProcessRouteQueryParam
from .service import ProcessRouteService


# 工艺路线接口路由
ProcessRouteRouter = APIRouter(
    route_class=OperationLogRoute,
    prefix="/process-routes",
    tags=["鑫兰工艺路线管理"],
)


@ProcessRouteRouter.get(
    "",
    summary="查询工艺路线列表",
    response_model=list[ProcessRouteOutSchema],
)
async def get_process_route_list_controller(
    # 接收 route_code、route_version、status 查询条件
    search: Annotated[ProcessRouteQueryParam, Depends()],

    # 获取数据库会话
    db: Annotated[AsyncSession, Depends(db_getter)],

    # 验证当前用户是否已经登录
    auth: Annotated[AuthSchema, Depends(AuthPermission([]))],
) -> JSONResponse:
    """
    查询当前租户的工艺路线列表。
    """

    # 调用 Service 层处理业务
    process_routes = await ProcessRouteService.get_list_service(
        session=db,
        tenant_id=auth.tenant_id,
        route_code=search.route_code,
        route_version=search.route_version,
        status=search.status,
    )

    # 使用项目统一的成功响应格式返回数据
    return SuccessResponse(
        data=process_routes,
        msg="工艺路线列表查询成功",
    )