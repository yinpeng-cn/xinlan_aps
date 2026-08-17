from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import SuccessResponse
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .schema import (
    ProcessOperationCreateSchema,
    ProcessOperationOutSchema,
    ProcessOperationUpdateSchema,
    ProcessRouteCreateSchema,
    ProcessRouteOutSchema,
    ProcessRouteQueryParam,
    ProcessRouteUpdateSchema,
)
from .service import ProcessOperationService, ProcessRouteService

# 工艺路线接口路由
ProcessRouteRouter = APIRouter(
    route_class=OperationLogRoute,
    prefix="/process-routes",
    tags=["鑫兰工艺数据"],
)


@ProcessRouteRouter.get(
    "/{route_id}/operations",
    summary="查询工艺路线步骤",
    response_model=list[ProcessOperationOutSchema],
)
async def get_process_operation_list_controller(
    route_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission([]))],
) -> JSONResponse:
    """查询指定工艺路线下的全部步骤。"""

    operations = await ProcessOperationService.get_list_service(
        session=db,
        tenant_id=auth.tenant_id,
        route_id=route_id,
    )
    return SuccessResponse(data=operations, msg="工艺路线步骤查询成功")


@ProcessRouteRouter.get(
    "/{route_id}/operations/{process_operation_id}",
    summary="查询工艺路线步骤详情",
    response_model=ProcessOperationOutSchema,
)
async def get_process_operation_detail_controller(
    route_id: int,
    process_operation_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission([]))],
) -> JSONResponse:
    """查询指定工艺路线中的某一个步骤。"""

    operation = await ProcessOperationService.get_detail_service(
        session=db,
        tenant_id=auth.tenant_id,
        route_id=route_id,
        process_operation_id=process_operation_id,
    )
    if operation is None:
        raise HTTPException(status_code=404, detail="工艺路线步骤不存在")
    return SuccessResponse(data=operation, msg="工艺路线步骤详情查询成功")


@ProcessRouteRouter.post(
    "/{route_id}/operations",
    summary="新增工艺路线步骤",
    response_model=ProcessOperationOutSchema,
)
async def create_process_operation_controller(
    route_id: int,
    data: ProcessOperationCreateSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission([]))],
) -> JSONResponse:
    """向指定工艺路线追加一个步骤。"""

    operation = await ProcessOperationService.create_service(
        session=db,
        tenant_id=auth.tenant_id,
        route_id=route_id,
        data=data,
    )
    return SuccessResponse(data=operation, msg="工艺路线步骤新增成功")


@ProcessRouteRouter.put(
    "/{route_id}/operations/{process_operation_id}",
    summary="修改工艺路线步骤",
    response_model=ProcessOperationOutSchema,
)
async def update_process_operation_controller(
    route_id: int,
    process_operation_id: int,
    data: ProcessOperationUpdateSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission([]))],
) -> JSONResponse:
    """修改指定工艺路线中的一个步骤。"""

    operation = await ProcessOperationService.update_service(
        session=db,
        tenant_id=auth.tenant_id,
        route_id=route_id,
        process_operation_id=process_operation_id,
        data=data,
    )
    if operation is None:
        raise HTTPException(status_code=404, detail="工艺路线步骤不存在")
    return SuccessResponse(data=operation, msg="工艺路线步骤修改成功")


@ProcessRouteRouter.delete(
    "/{route_id}/operations/{process_operation_id}",
    summary="停用工艺路线步骤",
    response_model=ProcessOperationOutSchema,
)
async def deactivate_process_operation_controller(
    route_id: int,
    process_operation_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission([]))],
) -> JSONResponse:
    """停用工艺路线步骤，不物理删除数据库记录。"""

    operation = await ProcessOperationService.deactivate_service(
        session=db,
        tenant_id=auth.tenant_id,
        route_id=route_id,
        process_operation_id=process_operation_id,
    )
    if operation is None:
        raise HTTPException(status_code=404, detail="工艺路线步骤不存在")
    return SuccessResponse(data=operation, msg="工艺路线步骤停用成功")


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


@ProcessRouteRouter.get(
    "/{route_id}",
    summary="查询工艺路线详情",
    response_model=ProcessRouteOutSchema,
)
async def get_process_route_detail_controller(
    route_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission([]))],
) -> JSONResponse:
    """根据 ID 查询工艺路线详情。"""

    # 调用 Service 查询详情
    process_route = await ProcessRouteService.get_detail_service(
        session=db,
        tenant_id=auth.tenant_id,
        route_id=route_id,
    )

    # 找不到时返回 404
    if process_route is None:

        raise HTTPException(
            status_code=404,
            detail="工艺路线不存在",
        )

    return SuccessResponse(
        data=process_route,
        msg="工艺路线详情查询成功",
    )


@ProcessRouteRouter.post(
    "",
    summary="新增工艺路线",
    response_model=ProcessRouteOutSchema,
)
async def create_process_route_controller(
    data: ProcessRouteCreateSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission([]))],
) -> JSONResponse:
    """新增一条工艺路线。"""

    # 调用 Service 新增数据
    process_route = await ProcessRouteService.create_service(
        session=db,
        tenant_id=auth.tenant_id,
        data=data,
    )

    return SuccessResponse(
        data=process_route,
        msg="工艺路线新增成功",
    )


@ProcessRouteRouter.put(
    "/{route_id}",
    summary="修改工艺路线",
    response_model=ProcessRouteOutSchema,
)
async def update_process_route_controller(
    route_id: int,
    update_data: ProcessRouteUpdateSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission([]))],
) -> JSONResponse:
    """修改指定工艺路线。"""

    # 调用 Service 修改数据
    process_route = await ProcessRouteService.update_service(
        session=db,
        tenant_id=auth.tenant_id,
        route_id=route_id,
        update_data=update_data,
    )

    # 找不到时返回 404
    if process_route is None:

        raise HTTPException(
            status_code=404,
            detail="工艺路线不存在",
        )

    return SuccessResponse(
        data=process_route,
        msg="工艺路线修改成功",
    )


@ProcessRouteRouter.delete(
    "/{route_id}",
    summary="停用工艺路线",
    response_model=ProcessRouteOutSchema,
)
async def deactivate_process_route_controller(
    route_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission([]))],
) -> JSONResponse:
    """停用工艺路线，不物理删除数据库记录。"""

    # 调用 Service 将状态修改为 INACTIVE
    process_route = await ProcessRouteService.deactivate_service(
        session=db,
        tenant_id=auth.tenant_id,
        route_id=route_id,
    )

    # 找不到时返回 404
    if process_route is None:

        raise HTTPException(
            status_code=404,
            detail="工艺路线不存在",
        )

    return SuccessResponse(
        data=process_route,
        msg="工艺路线停用成功",
    )
