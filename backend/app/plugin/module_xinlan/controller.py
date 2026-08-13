import urllib.parse
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import StreamResponse, SuccessResponse
from app.core.dependencies import get_current_user
from app.core.router_class import OperationLogRoute
from app.utils.common_util import bytes2file_response

from .service import (
    XinlanDashboardService,
    XinlanAlgorithmConfigService,
    XinlanEntityService,
    XinlanMetadataService,
    XinlanScheduleInputDiagnosticsService,
    XinlanScheduleInputPreviewService,
    XinlanSchedulePlanService,
    XinlanScheduleSuggestionPreviewService,
    XinlanSourceDataMaintenanceService,
)

XinlanRouter = APIRouter(route_class=OperationLogRoute, tags=["Xinlan Scheduling"])  # 创建鑫兰排程模块路由，并启用操作日志路由类
# APIRouter()表示创建一个 FastAPI 路由器
# route_class=OperationLogRoute表示使用自定义的路由类 OperationLogRoute，
# tags=["Xinlan Scheduling"]：在 Swagger 接口文档中，把这些接口归类到“Xinlan Scheduling”。

class XinlanScheduleTaskAdjustment(BaseModel):
# 定义一个名为XinlanScheduleTaskAdjustment的数据模型
# BaseModel 通常来自 Pydantic，作用是自动检查前端传来的数据是否符合要求    
    resource_id: int = Field(..., ge=1, description="Target machine ID")  
    planned_start: datetime = Field(..., description="Adjusted task start time") 
    reason: str = Field(..., min_length=1, max_length=500, description="Adjustment reason") 


class XinlanTaskExecutionFeedback(BaseModel):
    good_qty: Decimal | None = Field(None, ge=0, description="Completed good quantity")


class XinlanScheduleExceptionRegistration(BaseModel):
    exception_type: Literal["equipment_fault", "material_shortage", "delivery_risk"]
    reason: str = Field(..., min_length=1, max_length=500)
    occurred_at: datetime | None = None
    expected_recover_at: datetime | None = None
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] = "MEDIUM"
    shortage_qty: Decimal | None = Field(None, gt=0)
    due_at: datetime | None = None


class XinlanScheduleExceptionResolution(BaseModel):
    exception_type: Literal["equipment_fault", "material_shortage", "delivery_risk"]
    exception_id: int | None = Field(None, ge=1)
    due_at: datetime | None = None


class XinlanPlanAction(BaseModel):
    reason: str = Field(..., min_length=1, max_length=500)


class XinlanSourceDataUpdate(BaseModel):
    version: int = Field(..., ge=0)
    quantity: Decimal | None = Field(None, gt=0)
    material_ready_at: datetime | None = None
    status: str | None = Field(None, max_length=24)
    priority_no: int | None = Field(None, ge=1)
    batch_capacity: Decimal | None = Field(None, gt=0)
    calendar_type: str | None = Field(None, max_length=20)
    start_at: datetime | None = None
    end_at: datetime | None = None
    shift_name: str | None = Field(None, max_length=64)
    reason: str | None = Field(None, max_length=255)


class XinlanAlgorithmConfigUpdate(BaseModel):
    config_name: str = Field(..., min_length=1, max_length=128)
    description: str | None = Field(None, max_length=2000)
    tardiness_weight: int = Field(..., ge=1, le=100000)
    makespan_weight: int = Field(..., ge=0, le=10000)
    resource_rank_weight: int = Field(..., ge=0, le=10000)
    priority_weight: int = Field(..., ge=1, le=1000)
    solver_time_limit_seconds: int = Field(..., ge=1, le=60)
    solver_workers: int = Field(..., ge=1, le=32)
    random_seed: int = Field(..., ge=0, le=2147483647)


def _operator(auth: AuthSchema) -> tuple[int, str]:
    user = auth.user
    if user is None:
        return 0, "未知用户"
    return user.id, user.name or user.username


@XinlanRouter.get(
    "/health/database",
    summary="Xinlan database health",
    description="Read-only database connection and table-count diagnostics.",
)
async def get_database_health() -> JSONResponse:
    data = await XinlanMetadataService.get_database_health()
    return SuccessResponse(data=data, msg="Xinlan database health loaded")


@XinlanRouter.get(
    "/metadata/tables",
    summary="Xinlan table metadata",
    description="List formal xinlan_* tables and their column counts.",
)
async def get_xinlan_tables() -> JSONResponse:
    data = await XinlanMetadataService.list_xinlan_tables()
    return SuccessResponse(data=data, msg="Xinlan table metadata loaded")


@XinlanRouter.get(
    "/dashboard/overview",
    summary="Xinlan dashboard overview",
    description="Read-only count overview for core Xinlan business tables.",
)
async def get_dashboard_overview() -> JSONResponse:
    data = await XinlanDashboardService.get_overview()
    return SuccessResponse(data=data, msg="Xinlan dashboard overview loaded")


@XinlanRouter.get(
    "/schedule-input/preview",
    summary="Preview Xinlan scheduling input",
    description="Read-only preview of source data sections consumed by scheduling algorithms.",
)
async def get_schedule_input_preview(
    sample_size: int = Query(20, ge=0, le=100, description="Sample rows per section"),
) -> JSONResponse:
    data = await XinlanScheduleInputPreviewService.get_preview(sample_size=sample_size)
    return SuccessResponse(data=data, msg="Xinlan schedule input preview loaded")


@XinlanRouter.get(
    "/schedule-input/diagnostics",
    summary="Diagnose Xinlan scheduling input",
    description="Read-only diagnostics for whether source data can feed a scheduling run.",
)
async def get_schedule_input_diagnostics() -> JSONResponse:
    data = await XinlanScheduleInputDiagnosticsService.get_diagnostics()
    return SuccessResponse(data=data, msg="Xinlan schedule input diagnostics loaded")


@XinlanRouter.get(
    "/algorithm-config/active",
    summary="Get active Xinlan scheduling algorithm configuration",
)
async def get_active_algorithm_config(
    tenant_id: str = Query("mock_tenant"),
) -> JSONResponse:
    data = await XinlanAlgorithmConfigService.get_active_config(tenant_id)
    return SuccessResponse(data=data, msg="Xinlan scheduling configuration loaded")


@XinlanRouter.post(
    "/algorithm-config/versions",
    summary="Create and activate a Xinlan scheduling algorithm configuration version",
)
async def save_algorithm_config(
    payload: XinlanAlgorithmConfigUpdate,
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    tenant_id: str = Query("mock_tenant"),
) -> JSONResponse:
    operator_id, _ = _operator(auth)
    try:
        data = await XinlanAlgorithmConfigService.save_config(
            tenant_id,
            payload.config_name,
            payload.description,
            payload.model_dump(exclude={"config_name", "description"}),
            operator_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return SuccessResponse(data=data, msg="Xinlan scheduling configuration version activated")


@XinlanRouter.patch(
    "/source-data/{domain}/{record_id}",
    summary="Update whitelisted Xinlan mock source data",
    description="Controlled source-data editing limited to xinlan_auxiliary_schedule and mock_tenant.",
)
async def update_source_data(
    payload: XinlanSourceDataUpdate,
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    domain: Literal["production_batches", "machines", "resource_calendars"],
    record_id: int = Path(..., ge=1),
    tenant_id: str = Query("mock_tenant"),
) -> JSONResponse:
    operator_id, _ = _operator(auth)
    values = payload.model_dump(exclude={"version"}, exclude_unset=True)
    try:
        data = await XinlanSourceDataMaintenanceService.update_record(
            domain,
            record_id,
            tenant_id,
            payload.version,
            values,
            operator_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if data is None:
        raise HTTPException(status_code=404, detail="Source data record not found")
    return SuccessResponse(data=data, msg="Xinlan source data updated")


@XinlanRouter.get(
    "/schedule-suggestions/preview",
    summary="Preview Xinlan scheduling suggestions",
    description="Generate a non-persistent first-pass schedule suggestion.",
)
async def get_schedule_suggestion_preview(
    tenant_id: str = Query("mock_tenant", description="Tenant ID to preview"),
) -> JSONResponse:
    data = await XinlanScheduleSuggestionPreviewService.get_preview(tenant_id=tenant_id)
    return SuccessResponse(data=data, msg="Xinlan schedule suggestion preview loaded")


@XinlanRouter.post(
    "/schedule-plans/generate",
    summary="Generate and save a Xinlan draft schedule plan",
)
async def generate_schedule_plan(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    tenant_id: str = Query("mock_tenant", description="Tenant ID to schedule"),
) -> JSONResponse:
    try:
        operator_id, operator_name = _operator(auth)
        data = await XinlanSchedulePlanService.save_preview(
            tenant_id=tenant_id, operator_id=operator_id, operator_name=operator_name
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return SuccessResponse(data=data, msg="Xinlan draft schedule plan saved")


@XinlanRouter.get(
    "/schedule-plans",
    summary="List saved Xinlan schedule plans",
)
async def get_saved_schedule_plans(
    tenant_id: str = Query("mock_tenant", description="Tenant ID"),
    page_no: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Page size"),
) -> JSONResponse:
    data = await XinlanSchedulePlanService.list_plans(tenant_id, page_no, page_size)
    return SuccessResponse(data=data, msg="Xinlan saved schedule plans loaded")


@XinlanRouter.get(
    "/schedule-plans/{plan_id}",
    summary="Get a saved Xinlan schedule plan",
)
async def get_saved_schedule_plan(
    plan_id: int = Path(..., ge=1, description="Schedule plan ID"),
    tenant_id: str = Query("mock_tenant", description="Tenant ID"),
) -> JSONResponse:
    data = await XinlanSchedulePlanService.get_plan_detail(tenant_id, plan_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Schedule plan not found")
    return SuccessResponse(data=data, msg="Xinlan saved schedule plan loaded")


@XinlanRouter.get(
    "/schedule-plans/{plan_id}/export",
    summary="Export a saved Xinlan schedule plan",
    response_class=StreamResponse,
    responses={
        200: {
            "description": "Schedule plan workbook",
            "content": {
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {}
            },
        }
    },
)
async def export_saved_schedule_plan(
    _auth: Annotated[AuthSchema, Depends(get_current_user)],
    plan_id: int = Path(..., ge=1, description="Schedule plan ID"),
    tenant_id: str = Query("mock_tenant", description="Tenant ID"),
) -> StreamResponse:
    data = await XinlanSchedulePlanService.export_plan(tenant_id, plan_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Schedule plan not found")
    filename = urllib.parse.quote(f"鑫兰排程方案_{plan_id}.xlsx")
    return StreamResponse(
        data=bytes2file_response(data),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{filename}",
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@XinlanRouter.get(
    "/schedule-plans/{plan_id}/comparison",
    summary="Compare a re-solved Xinlan plan with its baseline",
)
async def get_schedule_plan_comparison(
    plan_id: int = Path(..., ge=1, description="Re-solved schedule plan ID"),
    tenant_id: str = Query("mock_tenant", description="Tenant ID"),
) -> JSONResponse:
    try:
        data = await XinlanSchedulePlanService.get_plan_comparison(tenant_id, plan_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if data is None:
        raise HTTPException(status_code=404, detail="Schedule plan not found")
    return SuccessResponse(data=data, msg="Xinlan schedule plan comparison loaded")


@XinlanRouter.get(
    "/schedule-plans/{plan_id}/audit",
    summary="List Xinlan schedule plan audit events",
)
async def get_schedule_plan_audit(
    plan_id: int = Path(..., ge=1, description="Schedule plan ID"),
    tenant_id: str = Query("mock_tenant", description="Tenant ID"),
    page_no: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    change_type: str | None = Query(None, max_length=64),
    task_no: str | None = Query(None, max_length=100),
    operator_name: str | None = Query(None, max_length=100),
    occurred_from: datetime | None = Query(None),
    occurred_to: datetime | None = Query(None),
) -> JSONResponse:
    try:
        data = await XinlanSchedulePlanService.get_plan_audit(
            tenant_id,
            plan_id,
            page_no,
            page_size,
            change_type,
            task_no,
            operator_name,
            occurred_from,
            occurred_to,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if data is None:
        raise HTTPException(status_code=404, detail="Schedule plan not found")
    return SuccessResponse(data=data, msg="Xinlan schedule plan audit loaded")


@XinlanRouter.get(
    "/schedule-plans/{plan_id}/audit/export",
    summary="Export filtered Xinlan schedule plan audit events",
    response_class=StreamResponse,
    responses={
        200: {
            "description": "Filtered audit workbook",
            "content": {
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {}
            },
        }
    },
)
async def export_schedule_plan_audit(
    _auth: Annotated[AuthSchema, Depends(get_current_user)],
    plan_id: int = Path(..., ge=1, description="Schedule plan ID"),
    tenant_id: str = Query("mock_tenant", description="Tenant ID"),
    change_type: str | None = Query(None, max_length=64),
    task_no: str | None = Query(None, max_length=100),
    operator_name: str | None = Query(None, max_length=100),
    occurred_from: datetime | None = Query(None),
    occurred_to: datetime | None = Query(None),
) -> StreamResponse:
    try:
        data = await XinlanSchedulePlanService.export_plan_audit(
            tenant_id,
            plan_id,
            change_type,
            task_no,
            operator_name,
            occurred_from,
            occurred_to,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if data is None:
        raise HTTPException(status_code=404, detail="Schedule plan not found")
    filename = urllib.parse.quote(f"鑫兰排程操作审计_{plan_id}.xlsx")
    return StreamResponse(
        data=bytes2file_response(data),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{filename}",
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@XinlanRouter.post(
    "/schedule-plans/{plan_id}/confirm",
    summary="Confirm a Xinlan draft schedule plan",
)
async def confirm_saved_schedule_plan(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    plan_id: int = Path(..., ge=1, description="Schedule plan ID"),
    tenant_id: str = Query("mock_tenant", description="Tenant ID"),
) -> JSONResponse:
    try:
        operator_id, operator_name = _operator(auth)
        data = await XinlanSchedulePlanService.confirm_plan(
            tenant_id, plan_id, operator_id, operator_name
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if data is None:
        raise HTTPException(status_code=404, detail="Schedule plan not found")
    return SuccessResponse(data=data, msg="Xinlan schedule plan confirmed")


@XinlanRouter.post("/schedule-plans/{plan_id}/cancel", summary="Cancel an unused Xinlan draft plan")
async def cancel_saved_schedule_plan(
    payload: XinlanPlanAction,
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    plan_id: int = Path(..., ge=1, description="Schedule plan ID"),
    tenant_id: str = Query("mock_tenant", description="Tenant ID"),
) -> JSONResponse:
    try:
        operator_id, operator_name = _operator(auth)
        data = await XinlanSchedulePlanService.cancel_plan(
            tenant_id, plan_id, payload.reason, operator_id, operator_name
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if data is None:
        raise HTTPException(status_code=404, detail="Schedule plan not found")
    return SuccessResponse(data=data, msg="Xinlan draft schedule plan cancelled")


@XinlanRouter.post("/schedule-plans/{plan_id}/activate", summary="Reactivate a confirmed Xinlan plan")
async def activate_saved_schedule_plan(
    payload: XinlanPlanAction,
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    plan_id: int = Path(..., ge=1, description="Schedule plan ID"),
    tenant_id: str = Query("mock_tenant", description="Tenant ID"),
) -> JSONResponse:
    try:
        operator_id, operator_name = _operator(auth)
        data = await XinlanSchedulePlanService.activate_plan(
            tenant_id, plan_id, payload.reason, operator_id, operator_name
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if data is None:
        raise HTTPException(status_code=404, detail="Schedule plan not found")
    return SuccessResponse(data=data, msg="Xinlan confirmed schedule plan activated")


@XinlanRouter.post(
    "/schedule-plans/{plan_id}/tasks/{task_id}/lock",
    summary="Lock a Xinlan schedule task",
)
async def lock_saved_schedule_task(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    plan_id: int = Path(..., ge=1, description="Schedule plan ID"),
    task_id: int = Path(..., ge=1, description="Schedule task ID"),
    tenant_id: str = Query("mock_tenant", description="Tenant ID"),
) -> JSONResponse:
    try:
        operator_id, operator_name = _operator(auth)
        data = await XinlanSchedulePlanService.set_task_lock(
            tenant_id, plan_id, task_id, locked=True,
            operator_id=operator_id, operator_name=operator_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if data is None:
        raise HTTPException(status_code=404, detail="Schedule task not found")
    return SuccessResponse(data=data, msg="Xinlan schedule task locked")


@XinlanRouter.post(
    "/schedule-plans/{plan_id}/tasks/{task_id}/unlock",
    summary="Unlock a Xinlan schedule task",
)
async def unlock_saved_schedule_task(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    plan_id: int = Path(..., ge=1, description="Schedule plan ID"),
    task_id: int = Path(..., ge=1, description="Schedule task ID"),
    tenant_id: str = Query("mock_tenant", description="Tenant ID"),
) -> JSONResponse:
    try:
        operator_id, operator_name = _operator(auth)
        data = await XinlanSchedulePlanService.set_task_lock(
            tenant_id, plan_id, task_id, locked=False,
            operator_id=operator_id, operator_name=operator_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if data is None:
        raise HTTPException(status_code=404, detail="Schedule task not found")
    return SuccessResponse(data=data, msg="Xinlan schedule task unlocked")


@XinlanRouter.get(
    "/schedule-plans/{plan_id}/tasks/{task_id}/adjustment-options",
    summary="List valid machines for a Xinlan schedule task adjustment",
)
async def get_schedule_task_adjustment_options(
    plan_id: int = Path(..., ge=1, description="Schedule plan ID"),
    task_id: int = Path(..., ge=1, description="Schedule task ID"),
    tenant_id: str = Query("mock_tenant", description="Tenant ID"),
) -> JSONResponse:
    data = await XinlanSchedulePlanService.get_task_adjustment_options(tenant_id, plan_id, task_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Schedule task not found")
    return SuccessResponse(data=data, msg="Xinlan task adjustment options loaded")


@XinlanRouter.post(
    "/schedule-plans/{plan_id}/tasks/{task_id}/adjust",
    summary="Manually adjust a Xinlan schedule task",
)
async def adjust_schedule_task(
    payload: XinlanScheduleTaskAdjustment,
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    plan_id: int = Path(..., ge=1, description="Schedule plan ID"),
    task_id: int = Path(..., ge=1, description="Schedule task ID"),
    tenant_id: str = Query("mock_tenant", description="Tenant ID"),
) -> JSONResponse:
    try:
        operator_id, operator_name = _operator(auth)
        data = await XinlanSchedulePlanService.adjust_task(
            tenant_id=tenant_id,
            plan_id=plan_id,
            task_id=task_id,
            resource_id=payload.resource_id,
            planned_start=payload.planned_start,
            reason=payload.reason,
            operator_id=operator_id,
            operator_name=operator_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if data is None:
        raise HTTPException(status_code=404, detail="Schedule task not found")
    return SuccessResponse(data=data, msg="Xinlan schedule task adjusted")


@XinlanRouter.post(
    "/schedule-plans/{plan_id}/tasks/{task_id}/execution/{action}",
    summary="Record Xinlan schedule task execution feedback",
)
async def record_schedule_task_execution(
    payload: XinlanTaskExecutionFeedback,
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    action: Literal["start", "pause", "complete"] = Path(..., description="Execution action"),
    plan_id: int = Path(..., ge=1, description="Schedule plan ID"),
    task_id: int = Path(..., ge=1, description="Schedule task ID"),
    tenant_id: str = Query("mock_tenant", description="Tenant ID"),
) -> JSONResponse:
    try:
        operator_id, operator_name = _operator(auth)
        data = await XinlanSchedulePlanService.record_task_execution(
            tenant_id=tenant_id,
            plan_id=plan_id,
            task_id=task_id,
            action=action,
            good_qty=payload.good_qty,
            operator_id=operator_id,
            operator_name=operator_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if data is None:
        raise HTTPException(status_code=404, detail="Schedule task not found")
    return SuccessResponse(data=data, msg="Xinlan task execution feedback recorded")


@XinlanRouter.get(
    "/schedule-plans/{plan_id}/impact-analysis",
    summary="Analyze Xinlan schedule exception impacts",
)
async def get_schedule_plan_impact_analysis(
    plan_id: int = Path(..., ge=1, description="Schedule plan ID"),
    tenant_id: str = Query("mock_tenant", description="Tenant ID"),
) -> JSONResponse:
    data = await XinlanSchedulePlanService.get_impact_analysis(tenant_id, plan_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Schedule plan not found")
    return SuccessResponse(data=data, msg="Xinlan schedule impact analysis loaded")


@XinlanRouter.post(
    "/schedule-plans/{plan_id}/replan",
    summary="Re-solve an impacted Xinlan schedule plan and save a new draft",
)
async def replan_saved_schedule_plan(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    plan_id: int = Path(..., ge=1, description="Baseline schedule plan ID"),
    tenant_id: str = Query("mock_tenant", description="Tenant ID"),
) -> JSONResponse:
    try:
        operator_id, operator_name = _operator(auth)
        data = await XinlanSchedulePlanService.replan_from_plan(
            tenant_id, plan_id, operator_id, operator_name
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if data is None:
        raise HTTPException(status_code=404, detail="Schedule plan not found")
    return SuccessResponse(data=data, msg="Xinlan impacted plan re-solved and saved as draft")


@XinlanRouter.post(
    "/schedule-plans/{plan_id}/tasks/{task_id}/exceptions",
    summary="Register a Xinlan source-data scheduling exception",
)
async def register_schedule_exception(
    payload: XinlanScheduleExceptionRegistration,
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    plan_id: int = Path(..., ge=1, description="Schedule plan ID"),
    task_id: int = Path(..., ge=1, description="Schedule task ID"),
    tenant_id: str = Query("mock_tenant", description="Tenant ID"),
) -> JSONResponse:
    try:
        operator_id, operator_name = _operator(auth)
        data = await XinlanSchedulePlanService.register_exception(
            tenant_id=tenant_id,
            plan_id=plan_id,
            task_id=task_id,
            **payload.model_dump(),
            operator_id=operator_id,
            operator_name=operator_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if data is None:
        raise HTTPException(status_code=404, detail="Schedule task not found")
    return SuccessResponse(data=data, msg="Xinlan scheduling exception registered")


@XinlanRouter.post(
    "/schedule-plans/{plan_id}/tasks/{task_id}/exceptions/resolve",
    summary="Resolve a Xinlan source-data scheduling exception",
)
async def resolve_schedule_exception(
    payload: XinlanScheduleExceptionResolution,
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    plan_id: int = Path(..., ge=1, description="Schedule plan ID"),
    task_id: int = Path(..., ge=1, description="Schedule task ID"),
    tenant_id: str = Query("mock_tenant", description="Tenant ID"),
) -> JSONResponse:
    try:
        operator_id, operator_name = _operator(auth)
        data = await XinlanSchedulePlanService.resolve_exception(
            tenant_id=tenant_id,
            plan_id=plan_id,
            task_id=task_id,
            **payload.model_dump(),
            operator_id=operator_id,
            operator_name=operator_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if data is None:
        raise HTTPException(status_code=404, detail="Schedule task not found")
    return SuccessResponse(data=data, msg="Xinlan scheduling exception resolved")


async def _list_domain(domain: str, page_no: int, page_size: int) -> JSONResponse:
    data = await XinlanEntityService.list_entities(
        domain=domain,
        page_no=page_no,
        page_size=page_size,
    )
    return SuccessResponse(data=data, msg="Xinlan list loaded")


async def _get_domain_detail(domain: str, id: int) -> JSONResponse:
    data = await XinlanEntityService.get_entity_detail(domain=domain, id=id)
    return SuccessResponse(data=data, msg="Xinlan detail loaded")


@XinlanRouter.get("/sales-orders/list", summary="List Xinlan sales orders")
async def list_sales_orders(
    page_no: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Page size"),
) -> JSONResponse:
    return await _list_domain("sales_orders", page_no, page_size)


@XinlanRouter.get("/sales-orders/detail/{id}", summary="Get Xinlan sales order detail")
async def get_sales_order_detail(id: int = Path(..., ge=1, description="Sales order ID")) -> JSONResponse:
    return await _get_domain_detail("sales_orders", id)


@XinlanRouter.get("/production-orders/list", summary="List Xinlan production orders")
async def list_production_orders(
    page_no: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Page size"),
) -> JSONResponse:
    return await _list_domain("production_orders", page_no, page_size)


@XinlanRouter.get(
    "/production-orders/detail/{id}",
    summary="Get Xinlan production order detail",
)
async def get_production_order_detail(
    id: int = Path(..., ge=1, description="Production order ID"),
) -> JSONResponse:
    return await _get_domain_detail("production_orders", id)


@XinlanRouter.get("/machines/list", summary="List Xinlan machines")
async def list_machines(
    page_no: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Page size"),
) -> JSONResponse:
    return await _list_domain("machines", page_no, page_size)


@XinlanRouter.get("/machines/detail/{id}", summary="Get Xinlan machine detail")
async def get_machine_detail(id: int = Path(..., ge=1, description="Machine ID")) -> JSONResponse:
    return await _get_domain_detail("machines", id)


@XinlanRouter.get("/schedule-plans/list", summary="List Xinlan schedule plans")
async def list_schedule_plans(
    page_no: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Page size"),
) -> JSONResponse:
    return await _list_domain("schedule_plans", page_no, page_size)


@XinlanRouter.get("/schedule-plans/detail/{id}", summary="Get Xinlan schedule plan detail")
async def get_schedule_plan_detail(
    id: int = Path(..., ge=1, description="Schedule plan ID"),
) -> JSONResponse:
    return await _get_domain_detail("schedule_plans", id)


@XinlanRouter.get("/schedule-tasks/list", summary="List Xinlan schedule tasks")
async def list_schedule_tasks(
    page_no: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Page size"),
) -> JSONResponse:
    return await _list_domain("schedule_tasks", page_no, page_size)


@XinlanRouter.get("/schedule-tasks/detail/{id}", summary="Get Xinlan schedule task detail")
async def get_schedule_task_detail(
    id: int = Path(..., ge=1, description="Schedule task ID"),
) -> JSONResponse:
    return await _get_domain_detail("schedule_tasks", id)
