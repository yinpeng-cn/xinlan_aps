from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query
from fastapi.responses import JSONResponse

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.request import PaginationService
from app.common.response import SuccessResponse
from app.core.base_params import PaginationQueryParam
from app.core.base_schema import BatchSetAvailable
from app.core.dependencies import AuthPermission
from app.core.logger import log
from app.core.router_class import OperationLogRoute

from .schema import TenantCreateSchema, TenantOutSchema, TenantQueryParam, TenantUpdateSchema
from .service import TenantService

TenantRouter = APIRouter(route_class=OperationLogRoute, prefix="/tenant", tags=["租户管理"])


@TenantRouter.get(
    "/list",
    summary="查询租户列表",
    description="查询租户列表（分页）",
    response_model=list[TenantOutSchema],
)
async def get_tenant_list_controller(
    paging_query: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[TenantQueryParam, Depends()],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:tenant:query"], check_data_scope=False))],
) -> JSONResponse:
    """
    查询租户列表

    参数:
    - paging_query (PaginationQueryParam): 分页查询参数
    - search (TenantQueryParam): 查询参数
    - auth (AuthSchema): 认证信息

    返回:
    - JSONResponse: 包含租户分页列表的响应
    """
    result_dict = await TenantService.get_tenant_page_service(
        auth=auth,
        page_no=paging_query.page_no,
        page_size=paging_query.page_size,
        search=search,
    )
    log.info("查询租户列表成功")
    return SuccessResponse(data=result_dict, msg="查询成功")


@TenantRouter.get(
    "/available",
    summary="查询可用租户列表",
    description="查询所有启用的租户列表",
    response_model=list[TenantOutSchema],
)
async def get_tenant_available_controller(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:tenant:query"], check_data_scope=False))],
) -> JSONResponse:
    """
    查询所有可用的租户列表

    参数:
    - auth (AuthSchema): 认证信息

    返回:
    - JSONResponse: 包含可用租户列表的响应
    """
    from .schema import TenantQueryParam

    search = {"status": "0"}
    result_dict_list = await TenantService.get_tenant_list_service(auth=auth, search=search)
    log.info("查询可用租户列表成功")
    return SuccessResponse(data=result_dict_list, msg="查询成功")


@TenantRouter.get(
    "/detail/{id}",
    summary="查询租户详情",
    description="查询租户详情",
    response_model=TenantOutSchema,
)
async def get_obj_detail_controller(
    id: Annotated[int, Path(description="租户ID")],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:tenant:detail"], check_data_scope=False))],
) -> JSONResponse:
    """
    查询租户详情

    参数:
    - id (int): 租户ID
    - auth (AuthSchema): 认证信息

    返回:
    - JSONResponse: 包含租户详情的响应
    """
    result_dict = await TenantService.get_tenant_detail_service(id=id, auth=auth)
    log.info(f"查询租户详情成功 {id}")
    return SuccessResponse(data=result_dict, msg="查询成功")


@TenantRouter.post(
    "/create",
    summary="创建租户",
    description="创建租户",
    response_model=TenantOutSchema,
)
async def create_obj_controller(
    data: TenantCreateSchema,
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:tenant:create"], check_data_scope=False))],
) -> JSONResponse:
    """
    创建租户

    参数:
    - data (TenantCreateSchema): 创建租户数据
    - auth (AuthSchema): 认证信息

    返回:
    - JSONResponse: 包含创建结果的响应
    """
    result_dict = await TenantService.create_tenant_service(data=data, auth=auth)
    log.info(f"创建租户成功: {result_dict}")
    return SuccessResponse(data=result_dict, msg="创建成功")


@TenantRouter.put(
    "/update/{id}",
    summary="修改租户",
    description="修改租户",
    response_model=TenantOutSchema,
)
async def update_obj_controller(
    data: TenantUpdateSchema,
    id: Annotated[int, Path(description="租户ID")],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:tenant:update"], check_data_scope=False))],
) -> JSONResponse:
    """
    修改租户

    参数:
    - data (TenantUpdateSchema): 修改租户数据
    - id (int): 租户ID
    - auth (AuthSchema): 认证信息

    返回:
    - JSONResponse: 包含修改结果的响应
    """
    result_dict = await TenantService.update_tenant_service(auth=auth, id=id, data=data)
    log.info(f"修改租户成功: {result_dict}")
    return SuccessResponse(data=result_dict, msg="修改成功")


@TenantRouter.delete(
    "/delete",
    summary="删除租户",
    description="删除租户",
)
async def delete_obj_controller(
    ids: Annotated[list[int], Body(description="ID列表")],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:tenant:delete"], check_data_scope=False))],
) -> JSONResponse:
    """
    删除租户

    参数:
    - ids (list[int]): 租户ID列表
    - auth (AuthSchema): 认证信息

    返回:
    - JSONResponse: 包含删除结果的响应
    """
    await TenantService.delete_tenant_service(ids=ids, auth=auth)
    log.info(f"删除租户成功: {ids}")
    return SuccessResponse(msg="删除成功")


@TenantRouter.patch(
    "/available/setting",
    summary="批量修改租户状态",
    description="批量修改租户状态",
)
async def batch_set_available_obj_controller(
    data: BatchSetAvailable,
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:tenant:patch"], check_data_scope=False))],
) -> JSONResponse:
    """
    批量修改租户状态

    参数:
    - data (BatchSetAvailable): 批量修改状态数据
    - auth (AuthSchema): 认证信息

    返回:
    - JSONResponse: 包含操作结果的响应
    """
    await TenantService.batch_set_available_service(data=data, auth=auth)
    log.info(f"批量修改租户状态成功: {data.ids}")
    return SuccessResponse(msg="操作成功")
