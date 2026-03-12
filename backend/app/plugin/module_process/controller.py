from typing import Annotated

from fastapi import APIRouter, Depends, Path
from fastapi.responses import JSONResponse

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.request import PaginationService
from app.common.response import SuccessResponse
from app.core.base_params import PaginationQueryParam
from app.core.dependencies import AuthPermission
from app.core.logger import log
from app.core.router_class import OperationLogRoute

from .schema import (
    ProcessCreateSchema,
    ProcessOutSchema,
    ProcessQueryParam,
    ProcessStatusUpdateSchema,
    ProcessUpdateSchema,
)
from .service import ProcessManageService

ProcessRouter = APIRouter(route_class=OperationLogRoute, tags=["工艺管理"])


@ProcessRouter.get(
    "/list",
    summary="工艺列表查询",
    description="根据条件查询工艺列表",
    response_model=list[ProcessOutSchema],
)
async def get_process_list_controller(
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[ProcessQueryParam, Depends()],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:process:query"]))],
) -> JSONResponse:
    """
    工艺列表查询

    参数:
    - page (PaginationQueryParam): 分页参数
    - search (ProcessQueryParam): 查询参数
    - auth (AuthSchema): 认证信息

    返回:
    - JSONResponse: 工艺列表
    """
    result_list = await ProcessManageService.get_process_list_service(
        auth=auth, search=search, order_by=page.order_by
    )
    result = await PaginationService.paginate(
        data_list=result_list,
        page_no=page.page_no,
        page_size=page.page_size,
    )
    log.info("查询工艺列表成功")
    return SuccessResponse(data=result, msg="查询工艺列表成功")


@ProcessRouter.get(
    "/detail/{process_code}",
    summary="工艺详情查询",
    description="根据工艺编号查询工艺详情",
    response_model=ProcessOutSchema,
)
async def get_process_detail_controller(
    process_code: Annotated[str, Path(description="工艺编号", max_length=32)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:process:detail"]))],
) -> JSONResponse:
    """
    工艺详情查询

    参数:
    - process_code (str): 工艺编号
    - auth (AuthSchema): 认证信息

    返回:
    - JSONResponse: 工艺详情
    """
    result = await ProcessManageService.get_process_detail_service(
        auth=auth, process_code=process_code
    )
    log.info(f"查询工艺详情成功: {process_code}")
    return SuccessResponse(data=result, msg="查询工艺详情成功")


@ProcessRouter.post(
    "/create",
    summary="创建工艺",
    description="创建新的工艺编号及参数",
    response_model=ProcessOutSchema,
)
async def create_process_controller(
    data: ProcessCreateSchema,
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:process:create"]))],
) -> JSONResponse:
    """
    创建工艺

    参数:
    - data (ProcessCreateSchema): 创建数据
    - auth (AuthSchema): 认证信息

    返回:
    - JSONResponse: 创建结果
    """
    result = await ProcessManageService.create_process_service(auth=auth, data=data)
    log.info(f"创建工艺成功: {result.get('process_code')}")
    return SuccessResponse(data=result, msg="创建工艺成功")


@ProcessRouter.put(
    "/update/{process_code}",
    summary="更新工艺",
    description="更新工艺参数信息",
    response_model=ProcessOutSchema,
)
async def update_process_controller(
    data: ProcessUpdateSchema,
    process_code: Annotated[str, Path(description="工艺编号", max_length=32)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:process:update"]))],
) -> JSONResponse:
    """
    更新工艺

    参数:
    - data (ProcessUpdateSchema): 更新数据
    - process_code (str): 工艺编号
    - auth (AuthSchema): 认证信息

    返回:
    - JSONResponse: 更新结果
    """
    result = await ProcessManageService.update_process_service(
        auth=auth, process_code=process_code, data=data
    )
    log.info(f"更新工艺成功: {process_code}")
    return SuccessResponse(data=result, msg="更新工艺成功")


@ProcessRouter.patch(
    "/status/{process_code}",
    summary="工艺状态变更",
    description="变更工艺状态: 启用/禁用/废弃",
    response_model=ProcessOutSchema,
)
async def update_process_status_controller(
    data: ProcessStatusUpdateSchema,
    process_code: Annotated[str, Path(description="工艺编号", max_length=32)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:process:status"]))],
) -> JSONResponse:
    """
    工艺状态变更

    参数:
    - data (ProcessStatusUpdateSchema): 状态数据
    - process_code (str): 工艺编号
    - auth (AuthSchema): 认证信息

    返回:
    - JSONResponse: 变更结果
    """
    result = await ProcessManageService.update_process_status_service(
        auth=auth, process_code=process_code, data=data
    )
    log.info(f"工艺状态变更成功: {process_code} -> {data.status}")
    return SuccessResponse(data=result, msg="工艺状态变更成功")
