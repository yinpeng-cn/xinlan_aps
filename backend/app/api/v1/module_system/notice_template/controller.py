from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path
from fastapi.responses import JSONResponse

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.request import PaginationService
from app.common.response import SuccessResponse
from app.core.base_params import PaginationQueryParam
from app.core.base_schema import BatchSetAvailable
from app.core.dependencies import AuthPermission
from app.core.logger import log
from app.core.router_class import OperationLogRoute

from .schema import (
    NoticeTemplateCreateSchema,
    NoticeTemplateOutSchema,
    NoticeTemplateQueryParam,
    NoticeTemplateUpdateSchema,
    SendTestEmailSchema,
    SendTestSmsSchema,
)
from .service import NoticeTemplateService

NoticeTemplateRouter = APIRouter(route_class=OperationLogRoute, prefix="/notice_template", tags=["通知模板管理"])


@NoticeTemplateRouter.get(
    "/list",
    summary="查询通知模板",
    description="查询通知模板",
    response_model=list[NoticeTemplateOutSchema],
)
async def get_list_controller(
    page: Annotated[PaginationQueryParam, Depends()],
    search: Annotated[NoticeTemplateQueryParam, Depends()],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:notice_template:query"]))],
) -> JSONResponse:
    result_dict_list = await NoticeTemplateService.get_list_service(
        auth=auth, search=search, order_by=page.order_by
    )
    result_dict = await PaginationService.paginate(
        data_list=result_dict_list,
        page_no=page.page_no,
        page_size=page.page_size,
    )
    log.info("查询通知模板成功")
    return SuccessResponse(data=result_dict, msg="查询通知模板成功")


@NoticeTemplateRouter.get(
    "/detail/{id}",
    summary="查询通知模板详情",
    description="查询通知模板详情",
    response_model=NoticeTemplateOutSchema,
)
async def get_detail_controller(
    id: Annotated[int, Path(description="通知模板ID")],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:notice_template:detail"]))],
) -> JSONResponse:
    result_dict = await NoticeTemplateService.get_detail_service(id=id, auth=auth)
    log.info(f"获取通知模板详情成功 {id}")
    return SuccessResponse(data=result_dict, msg="获取通知模板详情成功")


@NoticeTemplateRouter.post(
    "/create",
    summary="创建通知模板",
    description="创建通知模板",
    response_model=NoticeTemplateOutSchema,
)
async def create_controller(
    data: NoticeTemplateCreateSchema,
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:notice_template:create"]))],
) -> JSONResponse:
    result_dict = await NoticeTemplateService.create_service(auth=auth, data=data)
    log.info(f"创建通知模板成功: {result_dict}")
    return SuccessResponse(data=result_dict, msg="创建通知模板成功")


@NoticeTemplateRouter.put(
    "/update/{id}",
    summary="修改通知模板",
    description="修改通知模板",
    response_model=NoticeTemplateOutSchema,
)
async def update_controller(
    data: NoticeTemplateUpdateSchema,
    id: Annotated[int, Path(description="通知模板ID")],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:notice_template:update"]))],
) -> JSONResponse:
    result_dict = await NoticeTemplateService.update_service(auth=auth, id=id, data=data)
    log.info(f"修改通知模板成功: {result_dict}")
    return SuccessResponse(data=result_dict, msg="修改通知模板成功")


@NoticeTemplateRouter.delete(
    "/delete",
    summary="删除通知模板",
    description="删除通知模板",
)
async def delete_controller(
    ids: Annotated[list[int], Body(description="ID列表")],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:notice_template:delete"]))],
) -> JSONResponse:
    await NoticeTemplateService.delete_service(auth=auth, ids=ids)
    log.info(f"删除通知模板成功: {ids}")
    return SuccessResponse(msg="删除通知模板成功")


@NoticeTemplateRouter.patch(
    "/available/setting",
    summary="批量修改通知模板状态",
    description="批量修改通知模板状态",
)
async def batch_set_available_controller(
    data: BatchSetAvailable,
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:notice_template:patch"]))],
) -> JSONResponse:
    await NoticeTemplateService.set_available_service(auth=auth, data=data)
    log.info(f"批量修改通知模板状态成功: {data.ids}")
    return SuccessResponse(msg="批量修改通知模板状态成功")


@NoticeTemplateRouter.post(
    "/send_test/{id}",
    summary="发送测试邮件",
    description="使用模板的SMTP配置和变量替换发送测试邮件",
)
async def send_test_email_controller(
    id: Annotated[int, Path(description="通知模板ID")],
    data: SendTestEmailSchema,
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:notice_template:query"]))],
) -> JSONResponse:
    result = await NoticeTemplateService.send_test_email_service(auth=auth, template_id=id, data=data)
    log.info(f"发送测试邮件: template_id={id}")
    return SuccessResponse(data=result, msg="发送成功")


@NoticeTemplateRouter.post(
    "/send_test_sms/{id}",
    summary="发送测试短信",
    description="使用模板的阿里云短信配置和变量替换发送测试短信",
)
async def send_test_sms_controller(
    id: Annotated[int, Path(description="通知模板ID")],
    data: SendTestSmsSchema,
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_system:notice_template:query"]))],
) -> JSONResponse:
    result = await NoticeTemplateService.send_test_sms_service(auth=auth, template_id=id, data=data)
    log.info(f"发送测试短信: template_id={id}")
    return SuccessResponse(data=result, msg="发送成功")
