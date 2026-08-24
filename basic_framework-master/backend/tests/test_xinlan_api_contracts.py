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
from app.plugin.module_xinlan.resource.controller import ResourceRouter
from app.plugin.module_xinlan.schedule.controller import ScheduleRouter
from app.plugin.module_xinlan.production_batch.controller import ProductionBatchRouter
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
        ("GET", "/beams"): "module_xinlan:beam:query",
        ("GET", "/beams/forecast"): "module_xinlan:beam:query",
        ("GET", "/beams/{row_id}"): "module_xinlan:beam:query",
        ("POST", "/beams"): "module_xinlan:beam:create",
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
        ("POST", "/schedules/insert-analysis"): "module_xinlan:schedule:insert_analysis",
        ("GET", "/schedules/machine-load"): "module_xinlan:schedule:load",
        ("POST", "/schedules/generate"): "module_xinlan:schedule:generate",
        ("POST", "/schedules/plans/{plan_id}/confirm"): "module_xinlan:schedule:confirm",
        ("PUT", "/schedules/tasks/{task_id}"): "module_xinlan:schedule:adjust",
        ("POST", "/schedules/tasks/{task_id}/lock"): "module_xinlan:schedule:lock",
        ("POST", "/schedules/tasks/{task_id}/unlock"): "module_xinlan:schedule:unlock",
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
            ("POST", "/production-batches/by-order/{production_order_no}/confirm"): "module_xinlan:schedule:confirm",
            ("POST", "/production-batches/sync"): "module_xinlan:schedule:query",
            ("POST", "/production-batches/by-order/{production_order_no}/confirm-split-merge"): "module_xinlan:schedule:confirm",
            ("POST", "/production-batches/by-order/{production_order_no}/generate-split-merge-proposals"): "module_xinlan:schedule:generate",
            ("POST", "/production-batches/by-order/{production_order_no}/generate-schedule-chain"): "module_xinlan:schedule:generate",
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


def test_schedule_time_windows_overlap_only_when_they_cross() -> None:
    """相邻任务可以连续衔接，交叉任务必须被资源校验拦住。"""

    start_at = datetime(2026, 8, 20, 8, tzinfo=timezone.utc)
    assert ScheduleService._overlaps(start_at, start_at + timedelta(hours=2), start_at + timedelta(hours=1), start_at + timedelta(hours=3))
    assert not ScheduleService._overlaps(start_at, start_at + timedelta(hours=2), start_at + timedelta(hours=2), start_at + timedelta(hours=3))


def test_xinlan_openapi_uses_unified_response_schema() -> None:
    """Swagger 的成功响应必须描述真实的统一响应外层。"""

    openapi = create_app().openapi()
    expected_fields = {"code", "msg", "data", "status_code", "success"}

    xinlan_operations = [
        operation
        for path, path_item in openapi["paths"].items()
        if path.startswith("/xinlan/")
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


def test_schedule_adjust_rejects_invalid_final_window() -> None:
    """只修改结束时间时，也必须校验与数据库中原开始时间的组合结果。"""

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
        start_at=start_at,
        end_at=start_at + timedelta(hours=2),
        status="SCHEDULED",
        lock_state="UNLOCKED",
        sequence_no=1,
        warning_text=None,
        version=1,
    )
    session = SimpleNamespace(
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
