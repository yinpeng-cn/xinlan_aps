from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy import select

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import SuccessResponse
from app.core.dependencies import AuthPermission
from app.core.router_class import OperationLogRoute
from app.plugin.module_admin.common import list_rows, to_dict
from app.plugin.module_admin.tasks.model import AsyncTaskModel

from .model import (
    SchedulingGanttTaskModel,
    SchedulingPlanBatchModel,
    SchedulingResourceModel,
    SchedulingWorkOrderModel,
)

SchedulingRouter = APIRouter(route_class=OperationLogRoute, prefix="/scheduling", tags=["智能排产"])


@SchedulingRouter.get("/overview", summary="排产首页")
async def overview(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["scheduling:work_order:view"]))],
) -> JSONResponse:
    work_orders = (
        await auth.db.execute(
            select(SchedulingWorkOrderModel).where(
                SchedulingWorkOrderModel.tenant_id == auth.tenant_id
            )
        )
    ).scalars().all()
    resources = (
        await auth.db.execute(
            select(SchedulingResourceModel).where(
                SchedulingResourceModel.tenant_id == auth.tenant_id
            )
        )
    ).scalars().all()
    delayed = len([item for item in work_orders if str(item.priority) in {"urgent", "high", "2", "3"}])
    data = {
        "work_order_count": len(work_orders),
        "resource_count": len(resources),
        "delayed_warning_count": delayed,
        "avg_load_rate": round(
            sum(float(item.load_rate or 0) for item in resources) / max(len(resources), 1), 2
        ),
    }
    return SuccessResponse(data=data, msg="查询排产首页成功")


@SchedulingRouter.get("/work-orders", summary="工单池")
async def work_orders(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["scheduling:work_order:view"]))],
    page_no: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> JSONResponse:
    data = await list_rows(auth, SchedulingWorkOrderModel, page_no, page_size)
    return SuccessResponse(data=data, msg="查询工单成功")


@SchedulingRouter.get("/resources", summary="排产资源")
async def resources(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["scheduling:work_order:view"]))],
    page_no: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> JSONResponse:
    data = await list_rows(auth, SchedulingResourceModel, page_no, page_size)
    return SuccessResponse(data=data, msg="查询资源成功")


@SchedulingRouter.get("/plan-batches", summary="排产批次")
async def plan_batches(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["scheduling:plan:create"]))],
    page_no: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> JSONResponse:
    data = await list_rows(auth, SchedulingPlanBatchModel, page_no, page_size)
    return SuccessResponse(data=data, msg="查询批次成功")


@SchedulingRouter.post("/run", summary="执行排产")
async def run_schedule(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["scheduling:plan:solve"]))],
) -> JSONResponse:
    trace_id = f"req_{uuid4().hex[:12]}"
    task_id = f"task_sch_{uuid4().hex[:12]}"
    task = AsyncTaskModel(
        tenant_id=auth.tenant_id,
        task_id=task_id,
        module_code="scheduling",
        task_type="schedule_solve",
        task_name="智能排产求解",
        task_status="queued",
        progress=10,
        trace_id=trace_id,
        created_id=auth.user.id if auth.user else None,
        updated_id=auth.user.id if auth.user else None,
        request_payload={"source": "web"},
        result_payload={"message": "任务已进入统一任务中心"},
    )
    auth.db.add(task)
    await auth.db.flush()
    return SuccessResponse(
        data={"task_id": task_id, "status": "queued", "trace_id": trace_id},
        msg="排产任务已提交",
    )


@SchedulingRouter.get("/gantt", summary="甘特图")
async def gantt(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["scheduling:work_order:view"]))],
    page_no: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
) -> JSONResponse:
    data = await list_rows(auth, SchedulingGanttTaskModel, page_no, page_size)
    return SuccessResponse(data=data, msg="查询甘特图成功")


@SchedulingRouter.get("/analysis", summary="负荷分析")
async def analysis(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["scheduling:work_order:view"]))],
) -> JSONResponse:
    rows = (
        await auth.db.execute(
            select(SchedulingResourceModel).where(
                SchedulingResourceModel.tenant_id == auth.tenant_id
            )
        )
    ).scalars().all()
    return SuccessResponse(data=[to_dict(row) for row in rows], msg="查询负荷分析成功")
