"""
任务调度模块 Controller - API接口层
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from app.api.v1.module_monitor.scheduler.schema import (
    SchedulerCreateSchema,
    SchedulerListOutSchema,
    SchedulerOutSchema,
    SchedulerUpdateSchema,
)
from app.api.v1.module_monitor.scheduler.service import SchedulerService
from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import SuccessResponse
from app.core.dependencies import AuthPermission
from app.core.logger import log
from app.core.router_class import OperationLogRoute

SchedulerRouter = APIRouter(
    route_class=OperationLogRoute,
    prefix="/scheduler",
    tags=["任务调度"],
)


@SchedulerRouter.get(
    "/list",
    summary="获取任务列表",
    description="分页获取定时任务列表",
    response_model=SchedulerListOutSchema,
)
async def get_scheduler_list_controller(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_monitor:scheduler:query"]))],
    page: Annotated[int, Query(ge=1, description="页码")] = 1,
    size: Annotated[int, Query(ge=1, le=100, description="每页数量")] = 10,
    job_name: Annotated[str | None, Query(description="任务名称")] = None,
    job_group: Annotated[str | None, Query(description="任务分组")] = None,
    job_status: Annotated[str | None, Query(description="任务状态")] = None,
) -> JSONResponse:
    """
    获取任务列表

    参数:
        page: 页码
        size: 每页数量
        job_name: 任务名称（模糊查询）
        job_group: 任务分组
        job_status: 任务状态(0:正常 1:暂停)

    返回:
        JSONResponse: 任务列表
    """
    service = SchedulerService(auth=auth)
    offset = (page - 1) * size
    result = await service.list_schedulers_service(
        offset=offset,
        limit=size,
        job_name=job_name,
        job_group=job_group,
        job_status=job_status,
    )
    log.info("获取任务列表成功")
    return SuccessResponse(data=result, msg="获取任务列表成功")


@SchedulerRouter.get(
    "/detail/{id}",
    summary="获取任务详情",
    description="根据ID获取任务详情",
    response_model=SchedulerOutSchema,
)
async def get_scheduler_detail_controller(
    id: int,
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_monitor:scheduler:query"]))],
) -> JSONResponse:
    """
    获取任务详情

    参数:
        id: 任务记录ID

    返回:
        JSONResponse: 任务详情
    """
    service = SchedulerService(auth=auth)
    result = await service.get_scheduler_service(id)
    log.info(f"获取任务详情成功: ID={id}")
    return SuccessResponse(data=result, msg="获取任务详情成功")


@SchedulerRouter.post(
    "/create",
    summary="创建任务",
    description="创建新的定时任务",
    response_model=SchedulerOutSchema,
)
async def create_scheduler_controller(
    data: SchedulerCreateSchema,
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_monitor:scheduler:add"]))],
) -> JSONResponse:
    """
    创建任务

    参数:
        data: 任务创建数据

    返回:
        JSONResponse: 创建的任务详情
    """
    service = SchedulerService(auth=auth)
    result = await service.create_scheduler_service(data)
    log.info(f"创建任务成功: {data.job_id}")
    return SuccessResponse(data=result, msg="创建任务成功")


@SchedulerRouter.put(
    "/update/{id}",
    summary="更新任务",
    description="更新定时任务",
    response_model=SchedulerOutSchema,
)
async def update_scheduler_controller(
    id: int,
    data: SchedulerUpdateSchema,
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_monitor:scheduler:edit"]))],
) -> JSONResponse:
    """
    更新任务

    参数:
        id: 任务记录ID
        data: 任务更新数据

    返回:
        JSONResponse: 更新后的任务详情
    """
    service = SchedulerService(auth=auth)
    result = await service.update_scheduler_service(id, data)
    log.info(f"更新任务成功: ID={id}")
    return SuccessResponse(data=result, msg="更新任务成功")


@SchedulerRouter.delete(
    "/delete/{id}",
    summary="删除任务",
    description="删除定时任务",
)
async def delete_scheduler_controller(
    id: int,
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_monitor:scheduler:delete"]))],
) -> JSONResponse:
    """
    删除任务

    参数:
        id: 任务记录ID

    返回:
        JSONResponse: 删除结果
    """
    service = SchedulerService(auth=auth)
    await service.delete_scheduler_service(id)
    log.info(f"删除任务成功: ID={id}")
    return SuccessResponse(msg="删除任务成功")


@SchedulerRouter.post(
    "/pause/{id}",
    summary="暂停任务",
    description="暂停定时任务",
)
async def pause_scheduler_controller(
    id: int,
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_monitor:scheduler:edit"]))],
) -> JSONResponse:
    """
    暂停任务

    参数:
        id: 任务记录ID

    返回:
        JSONResponse: 暂停结果
    """
    service = SchedulerService(auth=auth)
    await service.pause_scheduler_service(id)
    log.info(f"暂停任务成功: ID={id}")
    return SuccessResponse(msg="暂停任务成功")


@SchedulerRouter.post(
    "/resume/{id}",
    summary="恢复任务",
    description="恢复定时任务",
)
async def resume_scheduler_controller(
    id: int,
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_monitor:scheduler:edit"]))],
) -> JSONResponse:
    """
    恢复任务

    参数:
        id: 任务记录ID

    返回:
        JSONResponse: 恢复结果
    """
    service = SchedulerService(auth=auth)
    await service.resume_scheduler_service(id)
    log.info(f"恢复任务成功: ID={id}")
    return SuccessResponse(msg="恢复任务成功")


@SchedulerRouter.post(
    "/run/{id}",
    summary="立即执行任务",
    description="立即执行一次定时任务",
)
async def run_scheduler_controller(
    id: int,
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_monitor:scheduler:edit"]))],
) -> JSONResponse:
    """
    立即执行任务

    参数:
        id: 任务记录ID

    返回:
        JSONResponse: 执行结果
    """
    service = SchedulerService(auth=auth)
    await service.run_scheduler_service(id)
    log.info(f"立即执行任务成功: ID={id}")
    return SuccessResponse(msg="立即执行任务成功")


@SchedulerRouter.get(
    "/running/jobs",
    summary="获取所有运行中的任务",
    description="获取 APScheduler 中所有运行中的任务",
)
async def get_scheduler_jobs_controller(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_monitor:scheduler:query"]))],
) -> JSONResponse:
    """
    获取所有运行中的任务

    返回:
        JSONResponse: 任务列表
    """
    service = SchedulerService(auth=auth)
    result = await service.get_scheduler_jobs_service()
    log.info("获取所有运行中的任务成功")
    return SuccessResponse(data=result, msg="获取所有运行中的任务成功")
