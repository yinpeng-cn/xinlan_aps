from fastapi import APIRouter, Path, Query
from fastapi.responses import JSONResponse

from app.common.response import SuccessResponse
from app.core.router_class import OperationLogRoute

from .service import (
    XinlanDashboardService,
    XinlanEntityService,
    XinlanMetadataService,
    XinlanScheduleInputDiagnosticsService,
    XinlanScheduleInputPreviewService,
    XinlanScheduleSuggestionPreviewService,
)

XinlanRouter = APIRouter(route_class=OperationLogRoute, tags=["Xinlan Scheduling"])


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
    "/schedule-suggestions/preview",
    summary="Preview Xinlan scheduling suggestions",
    description="Generate a non-persistent first-pass schedule suggestion.",
)
async def get_schedule_suggestion_preview(
    tenant_id: str = Query("mock_tenant", description="Tenant ID to preview"),
) -> JSONResponse:
    data = await XinlanScheduleSuggestionPreviewService.get_preview(tenant_id=tenant_id)
    return SuccessResponse(data=data, msg="Xinlan schedule suggestion preview loaded")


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
