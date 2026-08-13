from datetime import datetime, timedelta, timezone
from decimal import Decimal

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
    assert "/xinlan/algorithm-config/active" in paths
    assert "/xinlan/algorithm-config/versions" in paths
    assert "/xinlan/source-data/{domain}/{record_id}" in paths
    assert "/xinlan/schedule-suggestions/preview" in paths
    assert "/xinlan/schedule-plans/generate" in paths
    assert "/xinlan/schedule-plans" in paths
    assert "/xinlan/schedule-plans/{plan_id}" in paths
    assert "/xinlan/schedule-plans/{plan_id}/comparison" in paths
    assert "/xinlan/schedule-plans/{plan_id}/audit" in paths
    assert "/xinlan/schedule-plans/{plan_id}/audit/export" in paths
    assert "/xinlan/schedule-plans/{plan_id}/confirm" in paths
    assert "/xinlan/schedule-plans/{plan_id}/cancel" in paths
    assert "/xinlan/schedule-plans/{plan_id}/activate" in paths
    assert "/xinlan/schedule-plans/{plan_id}/tasks/{task_id}/lock" in paths
    assert "/xinlan/schedule-plans/{plan_id}/tasks/{task_id}/unlock" in paths
    assert "/xinlan/schedule-plans/{plan_id}/tasks/{task_id}/adjustment-options" in paths
    assert "/xinlan/schedule-plans/{plan_id}/tasks/{task_id}/adjust" in paths
    assert "/xinlan/schedule-plans/{plan_id}/tasks/{task_id}/execution/{action}" in paths
    assert "/xinlan/schedule-plans/{plan_id}/impact-analysis" in paths
    assert "/xinlan/schedule-plans/{plan_id}/replan" in paths
    assert "/xinlan/schedule-plans/{plan_id}/tasks/{task_id}/exceptions" in paths
    assert "/xinlan/schedule-plans/{plan_id}/tasks/{task_id}/exceptions/resolve" in paths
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
    assert data["ready"] == (len(data["errors"]) == 0)
    assert data["can_schedule"] == data["ready"]
    assert all(item["severity"] == "error" for item in data["errors"])
    assert set(expected_missing).issubset({item["section"] for item in data["errors"]})
    assert all("section_label" in item for item in data["errors"])
    assert "check_items" in data
    assert len(data["check_items"]) == len(data["required_sections"]) + len(data["optional_sections"])
    assert {item["status"] for item in data["check_items"]}.issubset({"pass", "warning", "error"})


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
    assert set(expected_missing).issubset({item["section"] for item in data["warnings"]})
    assert not any(item["section"] in data["optional_sections"] for item in data["errors"])
    assert "section_labels" in data
    assert data["section_labels"]["demand_lines"]


def test_source_data_maintenance_uses_strict_domain_and_field_whitelists():
    from app.plugin.module_xinlan.service import XinlanSourceDataMaintenanceService

    service = XinlanSourceDataMaintenanceService
    assert set(service.EDIT_CONFIGS) == {
        "production_batches",
        "machines",
        "resource_calendars",
    }
    assert service.REQUIRED_DATABASE == "xinlan_auxiliary_schedule"
    with pytest.raises(ValueError, match="Unsupported source-data domain"):
        service._get_config("sales_orders")
    with pytest.raises(ValueError, match="not editable"):
        service._validate_values(
            "machines",
            service.EDIT_CONFIGS["machines"],
            {"machine_name": "changed"},
        )


def test_source_data_maintenance_validates_statuses_and_calendar_range():
    from app.plugin.module_xinlan.service import XinlanSourceDataMaintenanceService

    service = XinlanSourceDataMaintenanceService
    with pytest.raises(ValueError, match="Unsupported status"):
        service._validate_values(
            "machines", service.EDIT_CONFIGS["machines"], {"status": "UNKNOWN"}
        )
    with pytest.raises(ValueError, match="later than"):
        service._validate_values(
            "resource_calendars",
            service.EDIT_CONFIGS["resource_calendars"],
            {
                "start_at": datetime(2026, 8, 12, 10, 0, tzinfo=timezone.utc),
                "end_at": datetime(2026, 8, 12, 9, 0, tzinfo=timezone.utc),
            },
        )
    values = service._validate_values(
        "production_batches",
        service.EDIT_CONFIGS["production_batches"],
        {"quantity": "100.5000", "status": "READY"},
    )
    assert values["quantity"] == Decimal("100.5000")


def test_algorithm_config_service_normalizes_defaults_and_validates_ranges():
    from app.plugin.module_xinlan.service import XinlanAlgorithmConfigService

    service = XinlanAlgorithmConfigService
    values = service._normalize_values({"tardiness_weight": 20000})
    assert values["tardiness_weight"] == 20000
    assert values["random_seed"] == 17
    with pytest.raises(ValueError, match="Unsupported scheduling parameters"):
        service._normalize_values({"unknown_weight": 1})
    with pytest.raises(ValueError, match="between 1 and 60"):
        service._normalize_values({"solver_time_limit_seconds": 61})


@pytest.mark.asyncio
async def test_active_algorithm_config_exposes_complete_solver_values():
    from app.plugin.module_xinlan.service import XinlanAlgorithmConfigService

    data = await XinlanAlgorithmConfigService.get_active_config("mock_tenant")
    assert set(data["values"]) == set(XinlanAlgorithmConfigService.DEFAULT_CONFIG)
    assert 1 <= data["values"]["solver_time_limit_seconds"] <= 60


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
async def test_exception_registration_creates_analyzable_equipment_fault():
    from sqlalchemy import text

    from app.core.database import engine
    from app.plugin.module_xinlan.service import XinlanSchedulePlanService

    plan_id = None
    plan_ids: list[int] = []
    fault_description = "TEST-EXCEPTION-REGISTRATION"
    try:
        saved = await XinlanSchedulePlanService.save_preview(
            "mock_tenant", operator_id=901, operator_name="异常登记测试用户"
        )
        plan_id = saved["plan"]["id"]
        plan_ids.append(plan_id)
        task = saved["tasks"][0]

        impact = await XinlanSchedulePlanService.register_exception(
            tenant_id="mock_tenant",
            plan_id=plan_id,
            task_id=task["id"],
            exception_type="equipment_fault",
            reason=fault_description,
            occurred_at=datetime.fromisoformat(task["planned_start"]),
            expected_recover_at=datetime.fromisoformat(task["planned_end"]),
            severity="HIGH",
            operator_id=901,
            operator_name="异常登记测试用户",
        )

        assert impact is not None
        assert any(
            item["task_id"] == task["id"] and item["impact_type"] == "设备故障"
            for item in impact["impacts"]
        )
        fault_impact = next(
            item
            for item in impact["impacts"]
            if item["task_id"] == task["id"] and item["source_type"] == "equipment_fault"
        )
        replanned = await XinlanSchedulePlanService.replan_from_plan(
            "mock_tenant", plan_id, operator_id=905, operator_name="异常重排测试用户"
        )
        assert replanned is not None
        replanned_id = replanned["plan"]["id"]
        plan_ids.append(replanned_id)
        with engine.connect() as conn:
            assert conn.execute(
                text("select baseline_plan_id from xinlan_schedule_plan where id = :plan_id"),
                {"plan_id": replanned_id},
            ).scalar_one() == plan_id
        replan_audit = await XinlanSchedulePlanService.get_plan_audit(
            "mock_tenant", replanned_id, change_type="PLAN_REPLANNED"
        )
        assert replan_audit is not None
        assert replan_audit["total"] == 1
        assert replan_audit["items"][0]["operator_id"] == 905
        assert replan_audit["items"][0]["operator_name"] == "异常重排测试用户"
        assert replan_audit["items"][0]["after_json"]["baseline_plan_id"] == plan_id
        comparison = await XinlanSchedulePlanService.get_plan_comparison("mock_tenant", replanned_id)
        assert comparison is not None
        assert comparison["baseline_plan_id"] == plan_id
        assert comparison["plan_id"] == replanned_id
        assert comparison["task_count"] == len(replanned["tasks"])
        assert comparison["changed_count"] >= 1
        assert all("delivery_change_minutes" in item for item in comparison["items"])
        resolved = await XinlanSchedulePlanService.resolve_exception(
            tenant_id="mock_tenant",
            plan_id=plan_id,
            task_id=task["id"],
            exception_type="equipment_fault",
            exception_id=fault_impact["exception_id"],
            operator_id=902,
            operator_name="异常处理测试用户",
        )
        assert resolved is not None
        assert not any(item["source_type"] == "equipment_fault" for item in resolved["impacts"])
        audit = await XinlanSchedulePlanService.get_plan_audit("mock_tenant", plan_id)
        assert audit is not None
        assert {item["change_type"] for item in audit["items"]} >= {
            "EXCEPTION_REGISTERED",
            "EXCEPTION_RESOLVED",
        }
        audit_by_type = {item["change_type"]: item for item in audit["items"]}
        assert audit_by_type["EXCEPTION_REGISTERED"]["operator_id"] == 901
        assert audit_by_type["EXCEPTION_REGISTERED"]["operator_name"] == "异常登记测试用户"
        assert audit_by_type["EXCEPTION_RESOLVED"]["operator_id"] == 902
        assert audit_by_type["EXCEPTION_RESOLVED"]["operator_name"] == "异常处理测试用户"
    finally:
        with engine.begin() as conn:
            conn.execute(
                text("delete from xinlan_equipment_fault where fault_description = :description"),
                {"description": fault_description},
            )
            if plan_ids:
                snapshot_ids = [
                    row.snapshot_id
                    for row in conn.execute(
                        text("select snapshot_id from xinlan_schedule_plan where id = any(:plan_ids)"),
                        {"plan_ids": plan_ids},
                    )
                ]
                conn.execute(
                    text("delete from xinlan_schedule_change_audit where plan_id = any(:plan_ids)"),
                    {"plan_ids": plan_ids},
                )
                conn.execute(
                    text("delete from xinlan_schedule_plan_metric where plan_id = any(:plan_ids)"),
                    {"plan_ids": plan_ids},
                )
                conn.execute(
                    text("delete from xinlan_schedule_task_batch where task_id in (select id from xinlan_schedule_task where plan_id = any(:plan_ids))"),
                    {"plan_ids": plan_ids},
                )
                conn.execute(
                    text("delete from xinlan_schedule_task where plan_id = any(:plan_ids)"),
                    {"plan_ids": plan_ids},
                )
                conn.execute(
                    text("delete from xinlan_schedule_plan where id = any(:plan_ids)"),
                    {"plan_ids": plan_ids},
                )
                if snapshot_ids:
                    conn.execute(
                        text("delete from xinlan_schedule_snapshot where id = any(:snapshot_ids)"),
                        {"snapshot_ids": snapshot_ids},
                    )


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


@pytest.mark.asyncio
async def test_schedule_plan_service_persists_and_reads_mock_plan():
    from io import BytesIO

    from openpyxl import load_workbook
    from sqlalchemy import text

    from app.core.database import engine
    from app.plugin.module_xinlan.service import XinlanSchedulePlanService

    plan_id = None
    snapshot_id = None
    try:
        detail = await XinlanSchedulePlanService.save_preview(tenant_id="mock_tenant")
        plan_id = detail["plan"]["id"]
        assert detail["persisted"] is True
        assert detail["plan"]["status"] == "DRAFT"
        assert detail["plan"]["solver_status"] in {"OPTIMAL", "FEASIBLE"}
        assert len(detail["tasks"]) == 4
        assert {task["batch_no"] for task in detail["tasks"]} == {
            "MOCK-BATCH-001",
            "MOCK-BATCH-002",
        }
        assert {metric["metric_code"] for metric in detail["metrics"]} == {
            "OBJECTIVE_VALUE",
            "SOLVER_TIME",
            "TASK_COUNT",
        }

        exported = await XinlanSchedulePlanService.export_plan("mock_tenant", plan_id)
        assert exported is not None
        workbook = load_workbook(BytesIO(exported), read_only=True)
        assert workbook.sheetnames == ["方案概览", "排程任务"]
        overview_rows = dict(
            workbook["方案概览"].iter_rows(min_row=2, values_only=True)
        )
        assert overview_rows["方案编号"] == detail["plan"]["plan_no"]
        assert overview_rows["方案状态"] == "草稿"
        assert overview_rows["任务数"] == 4
        task_rows = list(workbook["排程任务"].iter_rows(values_only=True))
        assert task_rows[0] == (
            "序号",
            "任务编号",
            "生产批次",
            "工序编码",
            "工序名称",
            "设备编码",
            "资源类型",
            "计划数量",
            "单位",
            "完成数量",
            "时长（分钟）",
            "计划开始时间",
            "计划结束时间",
            "实际开始时间",
            "实际结束时间",
            "执行状态",
            "锁定状态",
        )
        assert len(task_rows) == 5
        assert {row[2] for row in task_rows[1:]} == {"MOCK-BATCH-001", "MOCK-BATCH-002"}
        workbook.close()

        plans = await XinlanSchedulePlanService.list_plans("mock_tenant")
        assert any(item["id"] == plan_id and item["task_count"] == 4 for item in plans["items"])
        cancelled = await XinlanSchedulePlanService.cancel_plan(
            "mock_tenant", plan_id, "TEST-CANCEL-UNUSED-DRAFT"
        )
        assert cancelled is not None
        assert cancelled["plan"]["status"] == "CANCELLED"
        with engine.connect() as conn:
            assert conn.execute(
                text(
                    """
                    select count(*) from xinlan_schedule_change_audit
                    where plan_id = :plan_id and change_type = 'PLAN_GENERATED'
                    """
                ),
                {"plan_id": plan_id},
            ).scalar_one() == 1
            assert conn.execute(
                text(
                    """
                    select count(*) from xinlan_schedule_change_audit
                    where plan_id = :plan_id and change_type = 'PLAN_CANCELLED'
                    """
                ),
                {"plan_id": plan_id},
            ).scalar_one() == 1
            snapshot_id = conn.execute(
                text("select snapshot_id from xinlan_schedule_plan where id = :plan_id"),
                {"plan_id": plan_id},
            ).scalar_one()
    finally:
        if plan_id is not None:
            with engine.begin() as conn:
                conn.execute(
                    text("delete from xinlan_schedule_change_audit where plan_id = :plan_id"),
                    {"plan_id": plan_id},
                )
                conn.execute(
                    text("delete from xinlan_schedule_plan_metric where plan_id = :plan_id"),
                    {"plan_id": plan_id},
                )
                conn.execute(
                    text(
                        """
                        delete from xinlan_schedule_task_batch
                        where task_id in (select id from xinlan_schedule_task where plan_id = :plan_id)
                        """
                    ),
                    {"plan_id": plan_id},
                )
                conn.execute(
                    text("delete from xinlan_schedule_task where plan_id = :plan_id"),
                    {"plan_id": plan_id},
                )
                conn.execute(
                    text("delete from xinlan_schedule_plan where id = :plan_id"),
                    {"plan_id": plan_id},
                )
                if snapshot_id is not None:
                    conn.execute(
                        text("delete from xinlan_schedule_snapshot where id = :snapshot_id"),
                        {"snapshot_id": snapshot_id},
                    )


@pytest.mark.asyncio
async def test_schedule_plan_service_reactivates_confirmed_history_with_audit():
    from sqlalchemy import text

    from app.core.database import engine
    from app.plugin.module_xinlan.service import XinlanSchedulePlanService

    plan_ids: list[int] = []
    snapshot_ids: list[int] = []
    previous_active_ids: list[int] = []
    try:
        with engine.connect() as conn:
            previous_active_ids = [
                row.id
                for row in conn.execute(
                    text("select id from xinlan_schedule_plan where tenant_id = 'mock_tenant' and is_active = true")
                )
            ]
        first = await XinlanSchedulePlanService.save_preview("mock_tenant")
        second = await XinlanSchedulePlanService.save_preview("mock_tenant")
        plan_ids = [first["plan"]["id"], second["plan"]["id"]]
        await XinlanSchedulePlanService.confirm_plan("mock_tenant", plan_ids[0])
        await XinlanSchedulePlanService.confirm_plan("mock_tenant", plan_ids[1])

        activated = await XinlanSchedulePlanService.activate_plan(
            "mock_tenant", plan_ids[0], "TEST-REACTIVATE-HISTORY"
        )
        assert activated is not None
        assert activated["plan"]["is_active"] is True
        with engine.connect() as conn:
            active_ids = [
                row.id
                for row in conn.execute(
                    text("select id from xinlan_schedule_plan where tenant_id = 'mock_tenant' and is_active = true")
                )
            ]
            assert active_ids == [plan_ids[0]]
            assert conn.execute(
                text(
                    """
                    select count(*) from xinlan_schedule_change_audit
                    where plan_id = :plan_id and change_type = 'PLAN_REACTIVATED'
                    """
                ),
                {"plan_id": plan_ids[0]},
            ).scalar_one() == 1
    finally:
        if plan_ids:
            with engine.begin() as conn:
                snapshot_ids = [
                    row.snapshot_id
                    for row in conn.execute(
                        text("select snapshot_id from xinlan_schedule_plan where id = any(:plan_ids)"),
                        {"plan_ids": plan_ids},
                    )
                ]
                conn.execute(text("delete from xinlan_schedule_change_audit where plan_id = any(:plan_ids)"), {"plan_ids": plan_ids})
                conn.execute(text("delete from xinlan_schedule_plan_metric where plan_id = any(:plan_ids)"), {"plan_ids": plan_ids})
                conn.execute(text("delete from xinlan_schedule_task_batch where task_id in (select id from xinlan_schedule_task where plan_id = any(:plan_ids))"), {"plan_ids": plan_ids})
                conn.execute(text("delete from xinlan_schedule_task where plan_id = any(:plan_ids)"), {"plan_ids": plan_ids})
                conn.execute(text("delete from xinlan_schedule_plan where id = any(:plan_ids)"), {"plan_ids": plan_ids})
                if snapshot_ids:
                    conn.execute(text("delete from xinlan_schedule_snapshot where id = any(:snapshot_ids)"), {"snapshot_ids": snapshot_ids})
                conn.execute(text("update xinlan_schedule_plan set is_active = false where tenant_id = 'mock_tenant'"))
                if previous_active_ids:
                    conn.execute(
                        text("update xinlan_schedule_plan set is_active = true where id = any(:plan_ids)"),
                        {"plan_ids": previous_active_ids},
                    )


@pytest.mark.asyncio
async def test_schedule_plan_service_confirms_and_records_task_lock_events():
    from io import BytesIO

    from openpyxl import load_workbook
    from sqlalchemy import text

    from app.core.database import engine
    from app.plugin.module_xinlan.service import XinlanSchedulePlanService

    plan_id = None
    snapshot_id = None
    try:
        saved = await XinlanSchedulePlanService.save_preview(
            "mock_tenant", operator_id=903, operator_name="排程测试用户"
        )
        plan_id = saved["plan"]["id"]
        task_id = saved["tasks"][0]["id"]
        confirmed = await XinlanSchedulePlanService.confirm_plan(
            "mock_tenant", plan_id, operator_id=903, operator_name="排程测试用户"
        )
        assert confirmed is not None
        assert confirmed["plan"]["status"] == "CONFIRMED"

        locked = await XinlanSchedulePlanService.set_task_lock(
            "mock_tenant", plan_id, task_id, locked=True,
            operator_id=903, operator_name="排程测试用户",
        )
        assert locked is not None
        assert next(task for task in locked["tasks"] if task["id"] == task_id)["lock_state"] == "LOCKED"
        unlocked = await XinlanSchedulePlanService.set_task_lock(
            "mock_tenant", plan_id, task_id, locked=False,
            operator_id=903, operator_name="排程测试用户",
        )
        assert unlocked is not None
        assert next(task for task in unlocked["tasks"] if task["id"] == task_id)["lock_state"] == "UNLOCKED"

        audit = await XinlanSchedulePlanService.get_plan_audit("mock_tenant", plan_id)
        assert audit is not None
        assert audit["total"] == 4
        assert {item["change_type"] for item in audit["items"]} == {
            "PLAN_GENERATED",
            "PLAN_CONFIRMED",
            "TASK_LOCKED",
            "TASK_UNLOCKED",
        }
        lock_items = [item for item in audit["items"] if item["event_source"] == "LOCK"]
        assert {item["task_id"] for item in lock_items} == {task_id}
        assert all(item["task_no"] for item in lock_items)
        assert all(item["operator_id"] == 903 for item in audit["items"])
        assert all(item["operator_name"] == "排程测试用户" for item in audit["items"])

        filtered = await XinlanSchedulePlanService.get_plan_audit(
            "mock_tenant",
            plan_id,
            page_no=1,
            page_size=1,
            change_type="TASK_LOCKED",
            task_no=next(item for item in locked["tasks"] if item["id"] == task_id)["task_no"],
            operator_name="排程测试",
            occurred_from=datetime.now(timezone.utc) - timedelta(minutes=5),
            occurred_to=datetime.now(timezone.utc) + timedelta(minutes=5),
        )
        assert filtered is not None
        assert filtered["total"] == 1
        assert len(filtered["items"]) == 1
        assert filtered["items"][0]["change_type"] == "TASK_LOCKED"

        first_page = await XinlanSchedulePlanService.get_plan_audit(
            "mock_tenant", plan_id, page_no=1, page_size=2
        )
        assert first_page is not None
        assert first_page["total"] == 4
        assert len(first_page["items"]) == 2

        exported = await XinlanSchedulePlanService.export_plan_audit("mock_tenant", plan_id)
        assert exported is not None
        workbook = load_workbook(BytesIO(exported), read_only=True)
        worksheet = workbook["操作审计"]
        rows = list(worksheet.iter_rows(values_only=True))
        assert rows[0] == (
            "序号",
            "操作类型",
            "任务编号",
            "操作人ID",
            "操作人",
            "操作时间",
            "原因",
            "变更前",
            "变更后",
            "事件来源",
        )
        assert len(rows) == 5
        assert {row[1] for row in rows[1:]} == {
            "草稿方案生成",
            "方案确认",
            "任务锁定",
            "任务解锁",
        }
        workbook.close()

        filtered_export = await XinlanSchedulePlanService.export_plan_audit(
            "mock_tenant", plan_id, change_type="TASK_LOCKED", operator_name="排程测试"
        )
        assert filtered_export is not None
        workbook = load_workbook(BytesIO(filtered_export), read_only=True)
        rows = list(workbook["操作审计"].iter_rows(values_only=True))
        assert len(rows) == 2
        assert rows[1][1] == "任务锁定"
        assert rows[1][4] == "排程测试用户"
        workbook.close()

        with pytest.raises(ValueError, match="start time"):
            await XinlanSchedulePlanService.get_plan_audit(
                "mock_tenant",
                plan_id,
                occurred_from=datetime.now(timezone.utc) + timedelta(minutes=1),
                occurred_to=datetime.now(timezone.utc),
            )

        with engine.connect() as conn:
            assert conn.execute(
                text(
                    """
                    select count(*) from xinlan_schedule_lock_event
                    where tenant_id = 'mock_tenant' and task_id = :task_id
                      and action_type in ('LOCK', 'UNLOCK')
                    """
                ),
                {"task_id": task_id},
            ).scalar_one() == 2
            snapshot_id = conn.execute(
                text("select snapshot_id from xinlan_schedule_plan where id = :plan_id"),
                {"plan_id": plan_id},
            ).scalar_one()
    finally:
        if plan_id is not None:
            with engine.begin() as conn:
                conn.execute(
                    text("delete from xinlan_schedule_change_audit where plan_id = :plan_id"),
                    {"plan_id": plan_id},
                )
                conn.execute(
                    text("delete from xinlan_schedule_lock_event where task_id in (select id from xinlan_schedule_task where plan_id = :plan_id)"),
                    {"plan_id": plan_id},
                )
                conn.execute(
                    text("delete from xinlan_schedule_plan_metric where plan_id = :plan_id"),
                    {"plan_id": plan_id},
                )
                conn.execute(
                    text("delete from xinlan_schedule_task_batch where task_id in (select id from xinlan_schedule_task where plan_id = :plan_id)"),
                    {"plan_id": plan_id},
                )
                conn.execute(
                    text("delete from xinlan_schedule_task where plan_id = :plan_id"),
                    {"plan_id": plan_id},
                )
                conn.execute(
                    text("delete from xinlan_schedule_plan where id = :plan_id"),
                    {"plan_id": plan_id},
                )
                if snapshot_id is not None:
                    conn.execute(
                        text("delete from xinlan_schedule_snapshot where id = :snapshot_id"),
                        {"snapshot_id": snapshot_id},
                    )


@pytest.mark.asyncio
async def test_schedule_plan_service_adjusts_unlocked_task_and_records_audit():
    from sqlalchemy import text

    from app.core.database import engine
    from app.plugin.module_xinlan.service import XinlanSchedulePlanService

    plan_id = None
    snapshot_id = None
    try:
        saved = await XinlanSchedulePlanService.save_preview("mock_tenant")
        plan_id = saved["plan"]["id"]
        task = saved["tasks"][0]
        options = await XinlanSchedulePlanService.get_task_adjustment_options(
            "mock_tenant", plan_id, task["id"]
        )
        assert options is not None
        assert any(machine["id"] == task["resource_id"] for machine in options["machines"])

        adjusted = await XinlanSchedulePlanService.adjust_task(
            "mock_tenant",
            plan_id,
            task["id"],
            task["resource_id"],
            datetime.fromisoformat(task["planned_start"]),
            "模拟现场调整核验",
        )
        assert adjusted is not None
        assert next(item for item in adjusted["tasks"] if item["id"] == task["id"])["resource_id"] == task["resource_id"]
        await XinlanSchedulePlanService.set_task_lock("mock_tenant", plan_id, task["id"], locked=True)
        with pytest.raises(ValueError, match="cannot be adjusted"):
            await XinlanSchedulePlanService.adjust_task(
                "mock_tenant",
                plan_id,
                task["id"],
                task["resource_id"],
                datetime.fromisoformat(task["planned_start"]),
                "不允许调整锁定任务",
            )

        with engine.connect() as conn:
            assert conn.execute(
                text(
                    """
                    select count(*) from xinlan_schedule_change_audit
                    where tenant_id = 'mock_tenant' and plan_id = :plan_id and task_id = :task_id
                      and change_type = 'MANUAL_TASK_ADJUSTMENT'
                    """
                ),
                {"plan_id": plan_id, "task_id": task["id"]},
            ).scalar_one() == 1
            snapshot_id = conn.execute(
                text("select snapshot_id from xinlan_schedule_plan where id = :plan_id"),
                {"plan_id": plan_id},
            ).scalar_one()
    finally:
        if plan_id is not None:
            with engine.begin() as conn:
                conn.execute(
                    text("delete from xinlan_schedule_change_audit where plan_id = :plan_id"),
                    {"plan_id": plan_id},
                )
                conn.execute(
                    text("delete from xinlan_schedule_lock_event where task_id in (select id from xinlan_schedule_task where plan_id = :plan_id)"),
                    {"plan_id": plan_id},
                )
                conn.execute(
                    text("delete from xinlan_schedule_plan_metric where plan_id = :plan_id"),
                    {"plan_id": plan_id},
                )
                conn.execute(
                    text("delete from xinlan_schedule_task_batch where task_id in (select id from xinlan_schedule_task where plan_id = :plan_id)"),
                    {"plan_id": plan_id},
                )
                conn.execute(
                    text("delete from xinlan_schedule_task where plan_id = :plan_id"),
                    {"plan_id": plan_id},
                )
                conn.execute(
                    text("delete from xinlan_schedule_plan where id = :plan_id"),
                    {"plan_id": plan_id},
                )
                if snapshot_id is not None:
                    conn.execute(
                        text("delete from xinlan_schedule_snapshot where id = :snapshot_id"),
                        {"snapshot_id": snapshot_id},
                    )


@pytest.mark.asyncio
async def test_schedule_suggestion_preview_preserves_active_locked_tasks_when_resolving():
    from sqlalchemy import text

    from app.core.database import engine
    from app.plugin.module_xinlan.service import (
        XinlanSchedulePlanService,
        XinlanScheduleSuggestionPreviewService,
    )

    plan_ids: list[int] = []
    snapshot_ids: list[int] = []
    previous_active_plan_ids: list[int] = []
    try:
        with engine.connect() as conn:
            previous_active_plan_ids = [
                row.id
                for row in conn.execute(
                    text(
                        "select id from xinlan_schedule_plan where tenant_id = 'mock_tenant' and is_active = true"
                    )
                )
            ]

        saved = await XinlanSchedulePlanService.save_preview("mock_tenant")
        plan_ids.append(saved["plan"]["id"])
        snapshot_ids.append(saved["plan"]["snapshot_id"] if "snapshot_id" in saved["plan"] else 0)
        task = saved["tasks"][0]
        await XinlanSchedulePlanService.confirm_plan("mock_tenant", saved["plan"]["id"])
        await XinlanSchedulePlanService.set_task_lock(
            "mock_tenant", saved["plan"]["id"], task["id"], locked=True
        )

        preview = await XinlanScheduleSuggestionPreviewService.get_preview("mock_tenant")
        assert preview["can_schedule"] is True
        assert preview["locked_task_count"] == 1
        preserved = next(
            item
            for item in preview["tasks"]
            if item["production_batch_id"] == task["production_batch_id"]
            and item["process_operation_id"] == task["process_operation_id"]
        )
        assert preserved["machine_id"] == task["resource_id"]
        assert preserved["planned_start"] == task["planned_start"]
        assert preserved["planned_end"] == task["planned_end"]
        assert preserved["lock_state"] == "LOCKED"

        resaved = await XinlanSchedulePlanService.save_preview("mock_tenant")
        plan_ids.append(resaved["plan"]["id"])
        persisted_lock = next(
            item
            for item in resaved["tasks"]
            if item["production_batch_id"] == task["production_batch_id"]
            and item["process_operation_id"] == task["process_operation_id"]
        )
        assert persisted_lock["lock_state"] == "LOCKED"
    finally:
        if plan_ids:
            with engine.begin() as conn:
                snapshot_ids = [
                    row.snapshot_id
                    for row in conn.execute(
                        text("select snapshot_id from xinlan_schedule_plan where id = any(:plan_ids)"),
                        {"plan_ids": plan_ids},
                    )
                ]
                conn.execute(
                    text("delete from xinlan_schedule_lock_event where task_id in (select id from xinlan_schedule_task where plan_id = any(:plan_ids))"),
                    {"plan_ids": plan_ids},
                )
                conn.execute(
                    text("delete from xinlan_schedule_change_audit where plan_id = any(:plan_ids)"),
                    {"plan_ids": plan_ids},
                )
                conn.execute(
                    text("delete from xinlan_schedule_plan_metric where plan_id = any(:plan_ids)"),
                    {"plan_ids": plan_ids},
                )
                conn.execute(
                    text("delete from xinlan_schedule_task_batch where task_id in (select id from xinlan_schedule_task where plan_id = any(:plan_ids))"),
                    {"plan_ids": plan_ids},
                )
                conn.execute(
                    text("delete from xinlan_schedule_task where plan_id = any(:plan_ids)"),
                    {"plan_ids": plan_ids},
                )
                conn.execute(
                    text("delete from xinlan_schedule_plan where id = any(:plan_ids)"),
                    {"plan_ids": plan_ids},
                )
                if snapshot_ids:
                    conn.execute(
                        text("delete from xinlan_schedule_snapshot where id = any(:snapshot_ids)"),
                        {"snapshot_ids": snapshot_ids},
                    )
                conn.execute(
                    text("update xinlan_schedule_plan set is_active = false where tenant_id = 'mock_tenant'"),
                )
                if previous_active_plan_ids:
                    conn.execute(
                        text("update xinlan_schedule_plan set is_active = true where id = any(:plan_ids)"),
                        {"plan_ids": previous_active_plan_ids},
                    )


@pytest.mark.asyncio
async def test_schedule_plan_service_records_task_execution_feedback():
    from sqlalchemy import text

    from app.core.database import engine
    from app.plugin.module_xinlan.service import XinlanSchedulePlanService

    plan_id = None
    snapshot_id = None
    prior_active_ids: list[int] = []
    try:
        with engine.connect() as conn:
            prior_active_ids = [
                row.id
                for row in conn.execute(
                    text("select id from xinlan_schedule_plan where tenant_id = 'mock_tenant' and is_active = true")
                )
            ]
        saved = await XinlanSchedulePlanService.save_preview(
            "mock_tenant", operator_id=904, operator_name="执行反馈测试用户"
        )
        plan_id = saved["plan"]["id"]
        task = saved["tasks"][0]
        await XinlanSchedulePlanService.confirm_plan(
            "mock_tenant", plan_id, operator_id=904, operator_name="执行反馈测试用户"
        )

        started = await XinlanSchedulePlanService.record_task_execution(
            "mock_tenant", plan_id, task["id"], "start",
            operator_id=904, operator_name="执行反馈测试用户",
        )
        started_task = next(item for item in started["tasks"] if item["id"] == task["id"])
        assert started_task["execution_status"] == "RUNNING"
        assert started_task["lock_state"] == "LOCKED"
        assert started_task["actual_started_at"] is not None

        paused = await XinlanSchedulePlanService.record_task_execution(
            "mock_tenant", plan_id, task["id"], "pause",
            operator_id=904, operator_name="执行反馈测试用户",
        )
        paused_task = next(item for item in paused["tasks"] if item["id"] == task["id"])
        assert paused_task["execution_status"] == "LOCKED"
        assert paused_task["execution_display_status"] == "PAUSED"

        completed = await XinlanSchedulePlanService.record_task_execution(
            "mock_tenant", plan_id, task["id"], "complete", Decimal("100"),
            operator_id=904, operator_name="执行反馈测试用户",
        )
        completed_task = next(item for item in completed["tasks"] if item["id"] == task["id"])
        assert completed_task["execution_status"] == "DONE"
        assert completed_task["actual_finished_at"] is not None
        assert completed_task["completed_quantity"] == 100.0

        audit = await XinlanSchedulePlanService.get_plan_audit("mock_tenant", plan_id)
        assert audit is not None
        audit_by_type = {item["change_type"]: item for item in audit["items"]}
        assert set(audit_by_type) == {
            "PLAN_GENERATED",
            "PLAN_CONFIRMED",
            "TASK_STARTED",
            "TASK_PAUSED",
            "TASK_COMPLETED",
        }
        for change_type in ("TASK_STARTED", "TASK_PAUSED", "TASK_COMPLETED"):
            assert audit_by_type[change_type]["task_id"] == task["id"]
            assert audit_by_type[change_type]["task_no"] == task["task_no"]
            assert audit_by_type[change_type]["operator_id"] == 904
            assert audit_by_type[change_type]["operator_name"] == "执行反馈测试用户"
        assert audit_by_type["TASK_COMPLETED"]["after_json"]["good_qty"] == 100.0

        with engine.connect() as conn:
            reports = conn.execute(
                text(
                    """
                    select report_type, good_qty from xinlan_production_report
                    where tenant_id = 'mock_tenant' and task_id = :task_id and is_valid = true
                    order by id
                    """
                ),
                {"task_id": task["id"]},
            ).mappings().all()
            assert [report["report_type"] for report in reports] == ["START", "PROGRESS", "COMPLETE"]
            assert reports[-1]["good_qty"] == Decimal("100")
            snapshot_id = conn.execute(
                text("select snapshot_id from xinlan_schedule_plan where id = :plan_id"),
                {"plan_id": plan_id},
            ).scalar_one()
    finally:
        if plan_id is not None:
            with engine.begin() as conn:
                conn.execute(
                    text("delete from xinlan_production_report where task_id in (select id from xinlan_schedule_task where plan_id = :plan_id)"),
                    {"plan_id": plan_id},
                )
                conn.execute(
                    text("delete from xinlan_schedule_change_audit where plan_id = :plan_id"),
                    {"plan_id": plan_id},
                )
                conn.execute(
                    text("delete from xinlan_schedule_lock_event where task_id in (select id from xinlan_schedule_task where plan_id = :plan_id)"),
                    {"plan_id": plan_id},
                )
                conn.execute(
                    text("delete from xinlan_schedule_plan_metric where plan_id = :plan_id"),
                    {"plan_id": plan_id},
                )
                conn.execute(
                    text("delete from xinlan_schedule_task_batch where task_id in (select id from xinlan_schedule_task where plan_id = :plan_id)"),
                    {"plan_id": plan_id},
                )
                conn.execute(
                    text("delete from xinlan_schedule_task where plan_id = :plan_id"),
                    {"plan_id": plan_id},
                )
                conn.execute(
                    text("delete from xinlan_schedule_plan where id = :plan_id"),
                    {"plan_id": plan_id},
                )
                if snapshot_id is not None:
                    conn.execute(
                        text("delete from xinlan_schedule_snapshot where id = :snapshot_id"),
                        {"snapshot_id": snapshot_id},
                    )
                conn.execute(text("update xinlan_schedule_plan set is_active = false where tenant_id = 'mock_tenant'"))
                if prior_active_ids:
                    conn.execute(
                        text("update xinlan_schedule_plan set is_active = true where id = any(:plan_ids)"),
                        {"plan_ids": prior_active_ids},
                    )
