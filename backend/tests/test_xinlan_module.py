from datetime import datetime

import pytest


def test_xinlan_plugin_routes_are_registered():
    from app.core.discover import get_dynamic_router

    router = get_dynamic_router()
    paths = {route.path for route in router.routes}

    assert "/xinlan/health/database" in paths
    assert "/xinlan/metadata/tables" in paths
    assert "/xinlan/dashboard/overview" in paths
    assert "/xinlan/schedule-input/preview" in paths
    assert "/xinlan/schedule-input/diagnostics" in paths
    assert "/xinlan/schedule-suggestions/preview" in paths
    for prefix in [
        "/xinlan/sales-orders",
        "/xinlan/production-orders",
        "/xinlan/machines",
        "/xinlan/schedule-plans",
        "/xinlan/schedule-tasks",
    ]:
        assert f"{prefix}/list" in paths
        assert f"{prefix}/detail/{{id}}" in paths


def test_xinlan_module_is_not_disabled_by_dev_settings():
    from app.config.setting import settings

    assert "module_xinlan" not in settings.DISABLED_PLUGIN_MODULE_SET


@pytest.mark.asyncio
async def test_database_health_service_returns_connection_and_table_counts():
    from app.plugin.module_xinlan.service import XinlanMetadataService

    data = await XinlanMetadataService.get_database_health()

    assert data["database"] == "xinlan_auxiliary_schedule"
    assert data["table_count"] >= data["xinlan_table_count"] >= 49
    assert data["legacy_demo_table_count"] == 0


@pytest.mark.asyncio
async def test_table_metadata_service_only_returns_xinlan_tables():
    from app.plugin.module_xinlan.service import XinlanMetadataService

    data = await XinlanMetadataService.list_xinlan_tables()
    table_names = {item["table_name"] for item in data["tables"]}

    assert data["count"] >= 49
    assert "xinlan_schedule_plan" in table_names
    assert "xinlan_schedule_task" in table_names
    assert not any(name.startswith("schedule_") for name in table_names)


@pytest.mark.asyncio
async def test_dashboard_overview_service_counts_core_business_tables():
    from app.plugin.module_xinlan.service import XinlanDashboardService

    data = await XinlanDashboardService.get_overview()

    assert {
        "sales_orders",
        "sales_order_lines",
        "production_orders",
        "machines",
        "schedule_plans",
        "schedule_tasks",
    }.issubset(data)
    assert data["legacy_demo_tables"] == 0


def test_entity_service_exposes_only_formal_read_only_domains():
    from app.plugin.module_xinlan.service import XinlanEntityService

    assert set(XinlanEntityService.list_domains()) == {
        "sales_orders",
        "production_orders",
        "machines",
        "schedule_plans",
        "schedule_tasks",
    }


@pytest.mark.asyncio
async def test_entity_service_lists_domain_rows_with_pagination_shape():
    from app.plugin.module_xinlan.service import XinlanEntityService

    data = await XinlanEntityService.list_entities("sales_orders", page_no=1, page_size=5)

    assert data["domain"] == "sales_orders"
    assert data["page_no"] == 1
    assert data["page_size"] == 5
    assert data["total"] >= 0
    assert isinstance(data["items"], list)


@pytest.mark.asyncio
async def test_entity_service_detail_returns_none_for_missing_row():
    from app.plugin.module_xinlan.service import XinlanEntityService

    data = await XinlanEntityService.get_entity_detail("machines", id=0)

    assert data is None


@pytest.mark.asyncio
async def test_schedule_input_preview_returns_algorithm_input_sections():
    from app.plugin.module_xinlan.service import XinlanScheduleInputPreviewService

    data = await XinlanScheduleInputPreviewService.get_preview(sample_size=3)

    assert data["sample_size"] == 3
    assert set(data["summary"]) == {
        "demand_lines",
        "production_orders",
        "production_batches",
        "products",
        "process_routes",
        "process_operations",
        "operation_precedences",
        "resource_mappings",
        "machines",
        "resource_calendars",
        "inventory_lots",
        "in_transit_stocks",
    }
    assert set(data["sections"]) == set(data["summary"])
    for section_name, section in data["sections"].items():
        assert section["name"] == section_name
        assert section["count"] >= 0
        assert isinstance(section["sample"], list)
        assert len(section["sample"]) <= 3


@pytest.mark.asyncio
async def test_schedule_input_preview_is_read_only_and_uses_formal_tables():
    from app.plugin.module_xinlan.service import XinlanScheduleInputPreviewService

    data = await XinlanScheduleInputPreviewService.get_preview(sample_size=1)

    assert all(table.startswith("xinlan_") for table in data["source_tables"].values())
    assert not any(table.startswith("schedule_") for table in data["source_tables"].values())


@pytest.mark.asyncio
async def test_schedule_input_diagnostics_report_required_section_readiness():
    from app.plugin.module_xinlan.service import XinlanScheduleInputDiagnosticsService

    data = await XinlanScheduleInputDiagnosticsService.get_diagnostics()

    assert set(data["required_sections"]) == {
        "demand_lines",
        "production_orders",
        "production_batches",
        "products",
        "process_routes",
        "process_operations",
        "operation_precedences",
        "resource_mappings",
        "machines",
    }
    expected_missing = [
        section
        for section in data["required_sections"]
        if data["summary"].get(section, 0) <= 0
    ]
    assert data["missing_required_sections"] == expected_missing
    assert data["ready"] is (not expected_missing)
    assert data["can_schedule"] is data["ready"]
    assert all(item["severity"] == "error" for item in data["errors"])
    assert {item["section"] for item in data["errors"]} == set(expected_missing)


@pytest.mark.asyncio
async def test_schedule_input_diagnostics_keep_optional_sections_as_warnings():
    from app.plugin.module_xinlan.service import XinlanScheduleInputDiagnosticsService

    data = await XinlanScheduleInputDiagnosticsService.get_diagnostics()

    assert set(data["optional_sections"]) == {
        "resource_calendars",
        "inventory_lots",
        "in_transit_stocks",
    }
    expected_missing = [
        section
        for section in data["optional_sections"]
        if data["summary"].get(section, 0) <= 0
    ]
    assert data["missing_optional_sections"] == expected_missing
    assert all(item["severity"] == "warning" for item in data["warnings"])
    assert {item["section"] for item in data["warnings"]} == set(expected_missing)
    assert not any(item["section"] in data["optional_sections"] for item in data["errors"])


@pytest.mark.asyncio
async def test_schedule_suggestion_preview_returns_read_only_plan_for_ready_mock_data():
    from app.plugin.module_xinlan.service import XinlanScheduleSuggestionPreviewService

    data = await XinlanScheduleSuggestionPreviewService.get_preview(tenant_id="mock_tenant")

    assert data["persisted"] is False
    assert data["tenant_id"] == "mock_tenant"
    assert data["can_schedule"] is True
    assert data["solver"] == "cp_sat"
    assert "fallback_used" not in data
    assert data["solver_status"] in {"OPTIMAL", "FEASIBLE"}
    assert data["objective_value"] >= 0
    assert data["task_count"] == 4
    assert len(data["tasks"]) == 4
    assert {task["batch_no"] for task in data["tasks"]} == {
        "MOCK-BATCH-001",
        "MOCK-BATCH-002",
    }
    assert all(task["production_batch_id"] for task in data["tasks"])
    assert all(task["process_operation_id"] for task in data["tasks"])


@pytest.mark.asyncio
async def test_schedule_suggestion_preview_cp_sat_keeps_resource_intervals_non_overlapping():
    from app.plugin.module_xinlan.service import XinlanScheduleSuggestionPreviewService

    data = await XinlanScheduleSuggestionPreviewService.get_preview(tenant_id="mock_tenant")

    intervals_by_resource: dict[str, list[tuple[datetime, datetime]]] = {}
    for task in data["tasks"]:
        intervals_by_resource.setdefault(task["resource_code"], []).append(
            (
                datetime.fromisoformat(task["planned_start"]),
                datetime.fromisoformat(task["planned_end"]),
            )
        )

    for intervals in intervals_by_resource.values():
        ordered_intervals = sorted(intervals)
        for previous, current in zip(ordered_intervals, ordered_intervals[1:], strict=False):
            assert previous[1] <= current[0]


@pytest.mark.asyncio
async def test_schedule_suggestion_preview_avoids_active_machine_fault_window():
    from sqlalchemy import text

    from app.core.database import engine
    from app.plugin.module_xinlan.service import XinlanScheduleSuggestionPreviewService

    data = await XinlanScheduleSuggestionPreviewService.get_preview(tenant_id="mock_tenant")
    with engine.connect() as conn:
        fault = conn.execute(
            text(
                """
                select m.machine_code, f.fault_at, f.expected_recover_at
                from xinlan_equipment_fault f
                join xinlan_machine m on m.id = f.machine_id
                where f.tenant_id = 'mock_tenant' and f.status = 'ACCEPTED'
                """
            )
        ).mappings().one()

    fault_start = fault["fault_at"]
    fault_end = fault["expected_recover_at"]
    for task in data["tasks"]:
        if task["resource_code"] != fault["machine_code"]:
            continue
        task_start = datetime.fromisoformat(task["planned_start"])
        task_end = datetime.fromisoformat(task["planned_end"])
        assert task_end <= fault_start or task_start >= fault_end


@pytest.mark.asyncio
async def test_schedule_suggestion_preview_uses_ready_batches_and_route_precedence():
    from sqlalchemy import text

    from app.core.database import engine
    from app.plugin.module_xinlan.service import XinlanScheduleSuggestionPreviewService

    data = await XinlanScheduleSuggestionPreviewService.get_preview(tenant_id="mock_tenant")
    with engine.connect() as conn:
        precedence_rows = conn.execute(
            text(
                """
                select pp.predecessor_operation_id, pp.successor_operation_id,
                       pp.min_lag_minutes
                from xinlan_process_operation_precedence pp
                where pp.tenant_id = 'mock_tenant'
                """
            )
        ).mappings().all()

    assert precedence_rows
    for precedence in precedence_rows:
        for batch_no in ("MOCK-BATCH-001", "MOCK-BATCH-002"):
            predecessor = next(
                task
                for task in data["tasks"]
                if task["batch_no"] == batch_no
                and task["process_operation_id"] == precedence["predecessor_operation_id"]
            )
            successor = next(
                task
                for task in data["tasks"]
                if task["batch_no"] == batch_no
                and task["process_operation_id"] == precedence["successor_operation_id"]
            )
            assert successor["planned_start"] >= predecessor["planned_end"]


@pytest.mark.asyncio
async def test_schedule_suggestion_preview_excludes_non_ready_batches():
    from sqlalchemy import text

    from app.core.database import engine
    from app.plugin.module_xinlan.service import XinlanScheduleSuggestionPreviewService

    with engine.begin() as conn:
        conn.execute(
            text(
                """
                update xinlan_production_batch
                set status = 'MATERIAL_WAIT'
                where tenant_id = 'mock_tenant' and batch_no = 'MOCK-BATCH-002'
                """
            )
        )

    try:
        data = await XinlanScheduleSuggestionPreviewService.get_preview(tenant_id="mock_tenant")
    finally:
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    update xinlan_production_batch
                    set status = 'READY'
                    where tenant_id = 'mock_tenant' and batch_no = 'MOCK-BATCH-002'
                    """
                )
            )

    assert data["can_schedule"] is True
    assert {task["batch_no"] for task in data["tasks"]} == {"MOCK-BATCH-001"}


@pytest.mark.asyncio
async def test_schedule_suggestion_preview_never_uses_fallback_when_solver_unavailable(monkeypatch):
    import app.plugin.module_xinlan.service as service_module
    from app.plugin.module_xinlan.service import XinlanScheduleSuggestionPreviewService

    monkeypatch.setattr(service_module, "cp_model", None)

    data = await XinlanScheduleSuggestionPreviewService.get_preview(tenant_id="mock_tenant")

    assert data["can_schedule"] is False
    assert data["solver_status"] == "SOLVER_UNAVAILABLE"
    assert data["task_count"] == 0
    assert data["tasks"] == []
    assert "fallback_used" not in data


@pytest.mark.asyncio
async def test_schedule_suggestion_preview_returns_no_tasks_for_infeasible_calendar(monkeypatch):
    from app.plugin.module_xinlan.service import XinlanScheduleSuggestionPreviewService

    monkeypatch.setattr(
        XinlanScheduleSuggestionPreviewService,
        "_resource_windows",
        staticmethod(lambda *args, **kwargs: {}),
    )

    data = await XinlanScheduleSuggestionPreviewService.get_preview(tenant_id="mock_tenant")

    assert data["can_schedule"] is False
    assert data["solver_status"] == "INFEASIBLE"
    assert data["task_count"] == 0
    assert data["tasks"] == []


@pytest.mark.asyncio
async def test_schedule_suggestion_preview_does_not_schedule_when_input_not_ready():
    from app.plugin.module_xinlan.service import XinlanScheduleSuggestionPreviewService

    data = await XinlanScheduleSuggestionPreviewService.get_preview(tenant_id="missing_tenant")

    assert data["persisted"] is False
    assert data["tenant_id"] == "missing_tenant"
    assert data["can_schedule"] is False
    assert data["solver"] == "none"
    assert "fallback_used" not in data
    assert data["solver_status"] == "INPUT_NOT_READY"
    assert data["objective_value"] is None
    assert data["task_count"] == 0
    assert data["tasks"] == []
    assert data["diagnostics"]["errors"]
