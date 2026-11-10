import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi.routing import APIRoute
from pydantic import ValidationError

from app.core.exceptions import CustomException
from app.plugin.module_xinlan.customer.controller import CustomerRouter
from app.plugin.module_xinlan.process_route.controller import ProcessRouteRouter
from app.plugin.module_xinlan.process_route.schema import ProcessPrecedenceCreateSchema
from app.plugin.module_xinlan.production_batch.controller import ProductionBatchRouter
from app.plugin.module_xinlan.production_batch.service import ProductionBatchService
from app.plugin.module_xinlan.resource.controller import ResourceRouter
from app.plugin.module_xinlan.schedule.controller import ScheduleRouter
from app.plugin.module_xinlan.schedule.schema import ScheduleAdjustSchema
from app.plugin.module_xinlan.schedule.service import ScheduleService
from main import create_app


def test_xinlan_routes_require_business_permissions() -> None:
    """每个 Xinlan 接口都必须声明具体权限，不能退回仅验证登录。"""

    expected_permissions = {
        ("GET", "/customers"): "module_xinlan:customer:query",
        ("POST", "/customers"): "module_xinlan:customer:create",
        ("GET", "/customers/{customer_id}"): "module_xinlan:customer:query",
        ("PUT", "/customers/{customer_id}"): "module_xinlan:customer:update",
        ("DELETE", "/customers/{customer_id}"): "module_xinlan:customer:delete",
        (
            "GET",
            "/process-routes/{route_id}/operations",
        ): "module_xinlan:process_operation:query",
        (
            "GET",
            "/process-routes/{route_id}/operations/{process_operation_id}",
        ): "module_xinlan:process_operation:query",
        (
            "POST",
            "/process-routes/{route_id}/operations",
        ): "module_xinlan:process_operation:create",
        (
            "PUT",
            "/process-routes/{route_id}/operations/{process_operation_id}",
        ): "module_xinlan:process_operation:update",
        (
            "DELETE",
            "/process-routes/{route_id}/operations/{process_operation_id}",
        ): "module_xinlan:process_operation:delete",
        ("GET", "/process-routes"): "module_xinlan:process_route:query",
        ("GET", "/process-routes/{route_id}"): "module_xinlan:process_route:query",
        ("POST", "/process-routes"): "module_xinlan:process_route:create",
        ("PUT", "/process-routes/{route_id}"): "module_xinlan:process_route:update",
        ("DELETE", "/process-routes/{route_id}"): "module_xinlan:process_route:delete",
        ("POST", "/process-routes/import"): "module_xinlan:process_route:create",
        ("POST", "/process-routes/sync"): "module_xinlan:process_route:query",
        ("GET", "/process-routes/operations"): "module_xinlan:process_operation:query",
    }

    actual_permissions: dict[tuple[str, str], str] = {}
    for router in (CustomerRouter, ProcessRouteRouter):
        for route in router.routes:
            if not isinstance(route, APIRoute):
                continue

            auth_dependencies = [
                dependency.call
                for dependency in route.dependant.dependencies
                if type(dependency.call).__name__ == "AuthPermission"
            ]
            assert len(auth_dependencies) == 1
            assert len(auth_dependencies[0].permissions) == 1

            method = next(iter(route.methods))
            actual_permissions[(method, route.path)] = auth_dependencies[0].permissions[0]

    assert actual_permissions == expected_permissions


def test_xinlan_resource_routes_require_expected_permissions() -> None:
    """车间日历、织轴和钢筘接口必须分别保护读写权限。"""

    expected = {
        ("GET", "/workshop-calendars"): "module_xinlan:calendar:query",
        ("POST", "/workshop-calendars"): "module_xinlan:calendar:create",
        ("PUT", "/workshop-calendars/{row_id}"): "module_xinlan:calendar:update",
        ("DELETE", "/workshop-calendars/{row_id}"): "module_xinlan:calendar:delete",
        ("POST", "/workshop-calendars/sync"): "module_xinlan:calendar:query",
        ("POST", "/workshop-calendars/bulk"): "module_xinlan:calendar:update",
        ("DELETE", "/workshop-calendars/definition"): "module_xinlan:calendar:delete",
        ("GET", "/workshops"): "module_xinlan:calendar:query",
        ("GET", "/shift-templates"): "module_xinlan:calendar:query",
        ("POST", "/shift-templates"): "module_xinlan:calendar:create",
        ("PUT", "/shift-templates/{row_id}"): "module_xinlan:calendar:update",
        ("DELETE", "/shift-templates/{row_id}"): "module_xinlan:calendar:delete",
        ("GET", "/beams"): "module_xinlan:beam:query",
        ("GET", "/beams/forecast"): "module_xinlan:beam:query",
        ("GET", "/beams/form-options"): "module_xinlan:beam:query",
        ("GET", "/beams/meters-baseline"): "module_xinlan:beam:query",
        ("GET", "/beams/occupancy"): "module_xinlan:beam:query",
        ("GET", "/beams/{row_id}"): "module_xinlan:beam:query",
        ("POST", "/beams"): "module_xinlan:beam:create",
        ("POST", "/beams/history/import"): "module_xinlan:beam:update",
        ("POST", "/beams/{row_id}/events"): "module_xinlan:beam:update",
        ("PUT", "/beams/{row_id}"): "module_xinlan:beam:update",
        ("DELETE", "/beams/{row_id}"): "module_xinlan:beam:delete",
        ("GET", "/reeds"): "module_xinlan:reed:query",
        ("POST", "/reeds"): "module_xinlan:reed:create",
        ("PUT", "/reeds/{row_id}"): "module_xinlan:reed:update",
        ("DELETE", "/reeds/{row_id}"): "module_xinlan:reed:delete",
    }

    actual = {}
    for route in ResourceRouter.routes:
        if not isinstance(route, APIRoute):
            continue
        auth = [
            dependency.call
            for dependency in route.dependant.dependencies
            if type(dependency.call).__name__ == "AuthPermission"
        ]
        assert len(auth) == 1
        actual[(next(iter(route.methods)), route.path)] = auth[0].permissions[0]

    assert actual == expected


def test_xinlan_schedule_routes_require_expected_permissions() -> None:
    """计划排产查询、确认、调整和锁定操作必须分别保护。"""

    expected = {
        ("GET", "/schedules/overview"): "module_xinlan:schedule:query",
        ("GET", "/schedules/plans"): "module_xinlan:schedule:query",
        ("GET", "/schedules/tasks"): "module_xinlan:schedule:query",
        ("GET", "/schedules/tasks/{task_id}/dye-resources"): "module_xinlan:schedule:query",
        ("POST", "/schedules/insert-analysis"): "module_xinlan:schedule:insert_analysis",
        ("GET", "/schedules/machine-load"): "module_xinlan:schedule:load",
        ("POST", "/schedules/generate"): "module_xinlan:schedule:generate",
        ("POST", "/schedules/plans/{plan_id}/confirm"): "module_xinlan:schedule:confirm",
        ("PUT", "/schedules/tasks/{task_id}"): "module_xinlan:schedule:adjust",
        ("POST", "/schedules/tasks/adjust-batch"): "module_xinlan:schedule:adjust",
        ("POST", "/schedules/tasks/{task_id}/lock"): "module_xinlan:schedule:lock",
        ("POST", "/schedules/tasks/{task_id}/unlock"): "module_xinlan:schedule:unlock",
            ("POST", "/schedules/tasks/unlock-batch"): "module_xinlan:schedule:unlock",
        ("GET", "/schedules/mes-dispatches"): "module_xinlan:schedule:query",
        ("POST", "/schedules/mes-dispatches/{dispatch_no}/retry"): "module_xinlan:schedule:dispatch",
        ("POST", "/schedules/mes-export"): "module_xinlan:schedule:dispatch",
        ("POST", "/schedules/mes-send"): "module_xinlan:schedule:dispatch",
        ("POST", "/schedules/mes-verify"): "module_xinlan:schedule:query",
        ("POST", "/schedules/mes-receipts"): "module_xinlan:schedule:dispatch",
        ("POST", "/schedules/mes-preparation-status"): "module_xinlan:schedule:query",
        ("POST", "/schedules/dispatch-resource-receipts"): "module_xinlan:schedule:query",
        ("GET", "/schedules/unlock-requests"): "module_xinlan:schedule:query",
        ("POST", "/schedules/unlock-requests"): "module_xinlan:schedule:query",
        ("POST", "/schedules/unlock-requests/{request_no}/decision"): "module_xinlan:schedule:unlock",
    }

    actual = {}
    for route in ScheduleRouter.routes:
        if not isinstance(route, APIRoute):
            continue
        auth = [
            dependency.call
            for dependency in route.dependant.dependencies
            if type(dependency.call).__name__ == "AuthPermission"
        ]
        assert len(auth) == 1
        actual[(next(iter(route.methods)), route.path)] = auth[0].permissions[0]

    assert actual == expected


def test_production_batch_routes_require_schedule_permissions() -> None:
    """生产批次确认沿用排产查询和确认权限，避免出现无保护写接口。"""

    expected = {
        ("GET", "/production-batches"): "module_xinlan:schedule:query",
        ("GET", "/production-batches/{batch_id}"): "module_xinlan:schedule:query",
        ("GET", "/production-batches/by-order/{production_order_no}/context"): "module_xinlan:schedule:query",
        ("GET", "/production-batches/order-summaries"): "module_xinlan:schedule:query",
            ("POST", "/production-batches/by-order/{production_order_no}/confirm"): "module_xinlan:schedule:confirm",
            ("POST", "/production-batches/sync"): "module_xinlan:schedule:query",
            ("POST", "/production-batches/by-order/{production_order_no}/confirm-split-merge"): "module_xinlan:schedule:confirm",
            ("POST", "/production-batches/by-order/{production_order_no}/generate-split-merge-proposals"): "module_xinlan:schedule:generate",
            ("POST", "/production-batches/by-order/{production_order_no}/generate-schedule-chain"): "module_xinlan:schedule:generate",
            ("POST", "/production-batches/by-order/{production_order_no}/confirm-and-generate-schedule-chain"): "module_xinlan:schedule:confirm",
            ("POST", "/production-batches/by-order/{production_order_no}/recalculate-split-merge"): "module_xinlan:schedule:confirm",
            ("POST", "/production-batches/{batch_id}/confirm"): "module_xinlan:schedule:confirm",
    }
    actual = {}
    for route in ProductionBatchRouter.routes:
        if not isinstance(route, APIRoute):
            continue
        auth = [
            dependency.call
            for dependency in route.dependant.dependencies
            if type(dependency.call).__name__ == "AuthPermission"
        ]
        assert len(auth) == 1
        actual[(next(iter(route.methods)), route.path)] = auth[0].permissions[0]

    assert actual == expected


def test_locked_order_ignores_cancelled_batch_history() -> None:
    """已锁定判断只看当前有效批次，不能被历史取消批次误判为可确认。"""

    assert ProductionBatchService._all_active_batches_locked(
        {
            "batches": [
                {"status": "SCHEDULED"},
                {"status": "CANCELLED"},
            ]
        }
    )
    assert not ProductionBatchService._all_active_batches_locked(
        {
            "batches": [
                {"status": "READY"},
                {"status": "CANCELLED"},
            ]
        }
    )
    assert not ProductionBatchService._all_active_batches_locked(
        {"batches": [{"status": "CANCELLED"}]}
    )


def test_schedule_time_windows_overlap_only_when_they_cross() -> None:
    """相邻任务可以连续衔接，交叉任务必须被资源校验拦住。"""

    start_at = datetime(2026, 8, 20, 8, tzinfo=timezone.utc)
    assert ScheduleService._overlaps(start_at, start_at + timedelta(hours=2), start_at + timedelta(hours=1), start_at + timedelta(hours=3))
    assert not ScheduleService._overlaps(start_at, start_at + timedelta(hours=2), start_at + timedelta(hours=2), start_at + timedelta(hours=3))


def test_schedule_resource_mapping_rejects_wrong_machine() -> None:
    """试排必须使用产品工序映射的设备，不能把工序排到任意可用设备。"""

    operation = SimpleNamespace(operation_id=2, resource_type="MACHINE")
    dye_machine = SimpleNamespace(machine_code="DYE-01")
    weaving_machine = SimpleNamespace(machine_code="WEAVE-01")
    mapping = SimpleNamespace(resource_type="MACHINE", resource_code="DYE-01", status="ACTIVE")

    assert ScheduleService._machine_matches_operation(dye_machine, operation, [mapping])
    assert not ScheduleService._machine_matches_operation(weaving_machine, operation, [mapping])


def test_schedule_precedence_applies_finish_to_start_lag() -> None:
    """后置工序的最早开始时间必须晚于前置工序结束时间和最小滞后。"""

    start_at = datetime(2026, 8, 20, 8, tzinfo=timezone.utc)
    predecessor = SimpleNamespace(
        start_at=start_at,
        end_at=start_at + timedelta(hours=2),
    )
    operation = SimpleNamespace(operation_id=2)
    relation = SimpleNamespace(
        predecessor_operation_id=1,
        successor_operation_id=2,
        precedence_type="FS",
        min_lag_minutes=30,
    )

    earliest = ScheduleService._dependency_earliest(
        operation,
        {1: predecessor},
        [relation],
        start_at,
        60,
    )

    assert earliest == start_at + timedelta(hours=2, minutes=30)


def test_schedule_support_resource_reservation_detects_overlap() -> None:
    """织轴、钢筘和物料预占也必须遵守时间窗冲突规则。"""

    start_at = datetime(2026, 8, 20, 8, tzinfo=timezone.utc)
    reservation = SimpleNamespace(
        resource_type="BEAM",
        resource_code="BEAM-001",
        task_id=10,
        reserved_from=start_at,
        reserved_to=start_at + timedelta(hours=2),
    )

    assert ScheduleService._has_reservation_conflict(
        "BEAM",
        "BEAM-001",
        start_at + timedelta(minutes=30),
        start_at + timedelta(hours=3),
        [reservation],
    )
    assert not ScheduleService._has_reservation_conflict(
        "BEAM",
        "BEAM-001",
        start_at + timedelta(hours=2),
        start_at + timedelta(hours=3),
        [reservation],
    )


def test_schedule_reservation_specs_deduplicate_machine_and_support_resources() -> None:
    """确认和锁定使用同一资源清单，不能为同一资源写入重复预占。"""

    machine = SimpleNamespace(machine_code="WEAVE-01")

    assert ScheduleService._reservation_specs(
        machine,
        [
            ("BEAM", "BEAM-001"),
            ("COMB", "COMB-001"),
            ("MATERIAL", "YARN-001"),
            ("BEAM", "BEAM-001"),
            ("MACHINE", "WEAVE-01"),
        ],
    ) == [
        ("MACHINE", "WEAVE-01"),
        ("BEAM", "BEAM-001"),
        ("COMB", "COMB-001"),
        ("MATERIAL", "YARN-001"),
    ]


def test_schedule_resource_conflict_ignores_the_current_task_reservation() -> None:
    """已确认任务锁定或调整时，不能把自己的设备预占判为冲突。"""

    start_at = datetime(2026, 8, 20, 8, tzinfo=timezone.utc)
    machine = SimpleNamespace(id=1, machine_code="WEAVE-01")
    reservation = SimpleNamespace(
        task_id=10,
        resource_code="WEAVE-01",
        reserved_from=start_at,
        reserved_to=start_at + timedelta(hours=2),
    )

    assert not ScheduleService._has_resource_conflict(
        machine,
        start_at,
        start_at + timedelta(hours=2),
        [],
        [reservation],
        [],
        exclude_task_id=10,
    )


def test_schedule_material_codes_are_not_exclusive_resources() -> None:
    """同一纱线编码按数量供给，不应像织轴一样被时间窗互斥。"""

    start_at = datetime(2026, 8, 20, 8, tzinfo=timezone.utc)
    reservation = SimpleNamespace(
        task_id=10,
        resource_type="MATERIAL",
        resource_code="YARN-001",
        reserved_from=start_at,
        reserved_to=start_at + timedelta(hours=2),
    )

    assert not ScheduleService._has_reservation_conflict(
        "MATERIAL",
        "YARN-001",
        start_at + timedelta(minutes=30),
        start_at + timedelta(hours=3),
        [reservation],
    )


def test_schedule_resource_conflict_checks_unsaved_generated_task() -> None:
    """试排中的新任务还没有数据库 id，也必须阻止同设备时窗重叠。"""

    start_at = datetime(2026, 8, 20, 8, tzinfo=timezone.utc)
    machine = SimpleNamespace(id=1, machine_code="WEAVE-01")
    generated_task = SimpleNamespace(
        id=None,
        machine_id=1,
        start_at=start_at,
        end_at=start_at + timedelta(hours=2),
    )

    assert ScheduleService._has_resource_conflict(
        machine,
        start_at + timedelta(minutes=30),
        start_at + timedelta(hours=3),
        [generated_task],
        [],
        [],
    )


def test_schedule_reservation_sync_creates_updates_and_releases_duplicates() -> None:
    """资源同步要补齐缺项、更新时间窗，并避免同任务重复 HELD 记录。"""

    class Session:
        def __init__(self) -> None:
            self.added = []

        def add(self, item) -> None:
            self.added.append(item)

    start_at = datetime(2026, 8, 20, 8, tzinfo=timezone.utc)
    task = SimpleNamespace(
        id=10,
        start_at=start_at,
        end_at=start_at + timedelta(hours=2),
    )
    existing_machine = SimpleNamespace(
        task_id=10,
        resource_type="MACHINE",
        resource_code="WEAVE-01",
        reserved_from=start_at - timedelta(hours=1),
        reserved_to=start_at,
        status="HELD",
    )
    duplicate_machine = SimpleNamespace(
        task_id=10,
        resource_type="MACHINE",
        resource_code="WEAVE-01",
        reserved_from=start_at - timedelta(hours=1),
        reserved_to=start_at,
        status="HELD",
    )
    obsolete_beam = SimpleNamespace(
        task_id=10,
        resource_type="BEAM",
        resource_code="BEAM-OLD",
        reserved_from=start_at,
        reserved_to=start_at + timedelta(hours=2),
        status="HELD",
    )
    session = Session()

    ScheduleService._sync_task_reservations(
        session,
        "1",
        task,
        [("MACHINE", "WEAVE-01"), ("BEAM", "BEAM-001"), ("COMB", "COMB-001")],
        [existing_machine, duplicate_machine, obsolete_beam],
    )

    assert existing_machine.reserved_from == start_at
    assert existing_machine.reserved_to == start_at + timedelta(hours=2)
    assert duplicate_machine.status == "RELEASED"
    assert obsolete_beam.status == "RELEASED"
    assert {
        (reservation.resource_type, reservation.resource_code)
        for reservation in session.added
    } == {("BEAM", "BEAM-001"), ("COMB", "COMB-001")}


def test_schedule_workshop_query_normalizes_supported_values() -> None:
    """车间页面可以用中文参数，服务层统一使用稳定的内部分类。"""

    assert ScheduleService._workshop_kind("织造") == "weaving"
    assert ScheduleService._workshop_kind("dye") == "dye"
    assert ScheduleService._workshop_kind(None) is None

    try:
        ScheduleService._workshop_kind("后整理")
    except CustomException as error:
        assert error.status_code == 422
    else:
        raise AssertionError("未知车间参数必须被拒绝")


def test_schedule_overview_aggregates_all_chain_plans(monkeypatch) -> None:
    """联动总览必须汇总全部已建链方案，不能被旧的已确认方案独占视图。"""

    class _FakeScalars:
        def __init__(self, ids) -> None:
            self._ids = ids

        def scalars(self):
            return self

        def all(self):
            return self._ids

    class _FakeSession:
        async def execute(self, statement, params=None):
            return _FakeScalars([12, 21])

        async def scalars(self, statement):
            return _FakeScalars([object(), object()])

    plans = [
        {
            "id": 12,
            "status": "CONFIRMED",
            "tasks": [{"id": 146, "batch_id": 18}, {"id": 147, "batch_id": 19}],
        },
        {
            "id": 21,
            "status": "TRIAL",
            "tasks": [{"id": 200, "batch_id": 1}],
        },
    ]

    async def fake_plans_out(cls, session, plan_models):
        return plans

    monkeypatch.setattr(ScheduleService, "_plans_out", classmethod(fake_plans_out))
    result = asyncio.run(ScheduleService.overview(_FakeSession(), "1"))

    assert result["plan_ids"] == [21, 12]
    assert result["current_plan"]["id"] == 21
    assert result["plan_count"] == 2
    assert result["task_count"] == 3
    assert [task["id"] for task in result["tasks"]] == [200, 146, 147]


def test_xinlan_openapi_uses_unified_response_schema() -> None:
    """Swagger 的成功响应必须描述真实的统一响应外层。"""

    openapi = create_app().openapi()
    expected_fields = {"code", "msg", "data", "status_code", "success"}

    # 两个下载接口返回文件流，不适用统一 JSON 响应外层。
    file_download_paths = {
        "/xinlan/integration/export/{table_name}",
        "/xinlan/integration/backup/{backup_id}/download",
    }
    xinlan_operations = [
        operation
        for path, path_item in openapi["paths"].items()
        if path.startswith("/xinlan/") and path not in file_download_paths
        for method, operation in path_item.items()
        if method in {"get", "post", "put", "delete"}
    ]

    assert len(xinlan_operations) >= 15
    for operation in xinlan_operations:
        response_schema = operation["responses"]["200"]["content"][
            "application/json"
        ]["schema"]
        schema_name = response_schema["$ref"].rsplit("/", maxsplit=1)[-1]
        schema_properties = openapi["components"]["schemas"][schema_name]["properties"]
        assert set(schema_properties) == expected_fields


def test_schedule_adjust_rejects_invalid_final_window(monkeypatch) -> None:
    """只修改结束时间时，也必须校验与数据库中原开始时间的组合结果。"""

    monkeypatch.setattr(
        "app.plugin.module_xinlan.schedule.mes_dispatch.assert_not_dispatched",
        AsyncMock(),
    )
    monkeypatch.setattr(
        "app.plugin.module_xinlan.schedule.service.assert_plan_quantities",
        AsyncMock(),
    )
    start_at = datetime.now(timezone.utc)
    task = SimpleNamespace(
        id=1,
        tenant_id="1",
        tenant_name="测试租户",
        task_no="TASK-TEST-001",
        plan_id=1,
        batch_id=1,
        process_operation_id=1,
        machine_id=1,
        beam_id=1,
        beam_ids=None,
        beam_demand_qty=1,
        start_at=start_at,
        end_at=start_at + timedelta(hours=2),
        status="SCHEDULED",
        lock_state="UNLOCKED",
        sequence_no=1,
        warning_text=None,
        version=1,
    )
    session = SimpleNamespace(
        execute=AsyncMock(),
        scalar=AsyncMock(return_value=task),
        flush=AsyncMock(),
        add=lambda _item: None,
    )

    data = ScheduleAdjustSchema(
        end_at=start_at - timedelta(minutes=1),
        reason="验证非法时间窗口",
    )

    async def run_adjustment() -> None:
        await ScheduleService.adjust_task(session, "1", 1, data, None)

    try:
        asyncio.run(run_adjustment())
    except CustomException as error:
        assert error.status_code == 400
    else:
        raise AssertionError("非法排产时间窗口没有被拒绝")

    session.flush.assert_not_awaited()


def test_process_precedence_type_defaults_and_rejects_unknown_values() -> None:
    """The API accepts only the four dependency types understood by scheduling."""

    valid = ProcessPrecedenceCreateSchema(
        predecessor_operation_id=13,
        successor_operation_id=14,
    )
    assert valid.precedence_type == "FS"

    try:
        ProcessPrecedenceCreateSchema(
            predecessor_operation_id=13,
            successor_operation_id=14,
            precedence_type="XX",
        )
    except ValidationError:
        pass
    else:
        raise AssertionError("Unknown precedence types must be rejected")
