import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core import router_class as operation_log
from app.core.dependencies import db_getter, get_current_user
from app.core.exceptions import CustomException, handle_exception
from app.plugin.module_xinlan.customer.controller import CustomerRouter
from app.plugin.module_xinlan.equipment.controller import EquipmentFaultRouter
from app.plugin.module_xinlan.integration.service import IntegrationService
from app.plugin.module_xinlan.integration.controller import IntegrationRouter
from app.plugin.module_xinlan.process_route.controller import ProcessRouteRouter
from app.plugin.module_xinlan.process_route.schema import ProcessPrecedenceCreateSchema
from app.plugin.module_xinlan.production_batch.controller import (
    ProductionBatchRouter, confirm_and_generate_schedule_chain_controller,
)
from app.plugin.module_xinlan.production_batch.schema import ProductionBatchPlanSchema
from app.plugin.module_xinlan.production_batch.service import ProductionBatchService
from app.plugin.module_xinlan.resource.controller import ResourceRouter
from app.plugin.module_xinlan.schedule.controller import ScheduleRouter
from app.plugin.module_xinlan.schedule.schema import ScheduleAdjustSchema, ScheduleGenerateSchema
from app.plugin.module_xinlan.schedule.service import ScheduleService
from main import create_app


def test_batch_auto_schedule_confirms_after_assuming_machine_recovery(monkeypatch) -> None:
    service = ProductionBatchService
    context = {"batches": [{"id": 7, "status": "READY"}, {"id": 8, "status": "MATERIAL_WAIT"}]}
    risk = {"batch_id": 8, "label": "设备恢复假设", "detail": "设备 M1 当前停机"}
    plan = {"id": 21, "summary": {"assumed_machine_recovery": [risk]}}
    generate = AsyncMock(side_effect=[{"plan": {"id": 20}}, {"plan": plan}])
    missing_batch = CustomException(msg="批次未全部生成链路", status_code=409, data={"missing_batch_ids": [8]})
    check_coverage = AsyncMock(side_effect=[missing_batch, None])
    confirmed = {"id": 21, "status": "CONFIRMED", "summary": {"resource_risks": [risk]}}
    confirm_plan = AsyncMock(return_value=confirmed)
    rolled_back = []

    @asynccontextmanager
    async def savepoint():
        try:
            yield
        except CustomException as exc:
            rolled_back.append(exc)
            raise

    monkeypatch.setattr(service, "get_order_context", AsyncMock(return_value=context))
    monkeypatch.setattr(service, "confirm_split_merge", AsyncMock(return_value=context))
    monkeypatch.setattr(service, "generate_schedule_chain", generate)
    monkeypatch.setattr(service, "_assert_plan_covers_batches", check_coverage)
    monkeypatch.setattr(ScheduleService, "confirm_plan", confirm_plan)

    result = asyncio.run(service.confirm_and_generate_schedule_chain(
        SimpleNamespace(begin_nested=savepoint, flush=AsyncMock()), "1", "PO1", ProductionBatchPlanSchema(), None,
    ))

    assert rolled_back == [missing_batch]
    assert [call.kwargs["assume_machine_recovery"] for call in generate.await_args_list] == [False, True]
    assert generate.await_args.kwargs["allow_material_wait_batch_ids"] == {8}
    assert generate.await_args.kwargs["include_overview_chains"] is True
    confirm_plan.assert_awaited_once()
    assert confirm_plan.await_args.args[2] == 21
    assert confirm_plan.await_args.args[3].batch_ids == [7, 8]
    assert confirm_plan.await_args.kwargs["fresh_generation"] is True
    assert result["formal_schedule_status"] == "confirmed"
    assert result["plan"] == confirmed
    assert result["risks"] == [risk]


def test_batch_auto_schedule_reports_database_deadlock_as_retryable(monkeypatch):
    driver_error = RuntimeError("database lock conflict")
    driver_error.sqlstate = "40P01"
    monkeypatch.setattr(ProductionBatchService, "confirm_and_generate_schedule_chain",
                        AsyncMock(side_effect=DBAPIError(None, None, driver_error)))
    with pytest.raises(HTTPException) as error:
        asyncio.run(confirm_and_generate_schedule_chain_controller(
            "PO1", ProductionBatchPlanSchema(), SimpleNamespace(), SimpleNamespace(tenant_id="1", user=None),
        ))
    assert error.value.status_code == 409


def test_piece_dye_workshop_choice_is_required_and_tenant_scoped() -> None:
    piece_dye = {
        "scheduling_parameters": {"dye_mode": "片染"},
        "process_card": {"operations": [{"operation_name": "片染"}]},
    }
    with pytest.raises(CustomException, match="请选择片染适配车间"):
        asyncio.run(ProductionBatchService._validate_dye_workshop_choice(
            SimpleNamespace(), "1", piece_dye, None,
        ))

    valid_result = SimpleNamespace(
        mappings=lambda: SimpleNamespace(
            first=lambda: {"id": 1, "workshop_code": "WS-DY-01", "workshop_name": "片染车间"}
        )
    )
    session = SimpleNamespace(execute=AsyncMock(return_value=valid_result))
    selected = asyncio.run(ProductionBatchService._validate_dye_workshop_choice(
        session, "1", piece_dye, "WS-DY-01",
    ))
    assert selected == {"id": 1, "workshop_code": "WS-DY-01", "workshop_name": "片染车间"}

    missing_result = SimpleNamespace(
        mappings=lambda: SimpleNamespace(first=lambda: None)
    )
    session.execute = AsyncMock(return_value=missing_result)
    with pytest.raises(CustomException, match="不存在或不属于当前租户"):
        asyncio.run(ProductionBatchService._validate_dye_workshop_choice(
            session, "1", piece_dye, "WS-DY-99",
        ))


def test_beam_dye_workshop_choice_is_required_and_scoped() -> None:
    beam_dye = {
        "scheduling_parameters": {"dye_mode": "束染"},
        "process_card": {"operations": [{"operation_name": "束染"}]},
    }
    with pytest.raises(CustomException, match="请选择束染适配车间"):
        asyncio.run(ProductionBatchService._validate_dye_workshop_choice(
            SimpleNamespace(), "1", beam_dye, None,
        ))

    valid_result = SimpleNamespace(
        mappings=lambda: SimpleNamespace(
            first=lambda: {"id": 3, "workshop_code": "WS-DY-03", "workshop_name": "束染车间"}
        )
    )
    session = SimpleNamespace(execute=AsyncMock(return_value=valid_result))
    selected = asyncio.run(ProductionBatchService._validate_dye_workshop_choice(
        session, "1", beam_dye, "WS-DY-03",
    ))
    assert selected == {"id": 3, "workshop_code": "WS-DY-03", "workshop_name": "束染车间"}

    wrong_type_result = SimpleNamespace(
        mappings=lambda: SimpleNamespace(
            first=lambda: {"id": 1, "workshop_code": "WS-DY-01", "workshop_name": "片染车间"}
        )
    )
    session.execute = AsyncMock(return_value=wrong_type_result)
    with pytest.raises(CustomException, match="束染适配车间不存在或不属于当前租户"):
        asyncio.run(ProductionBatchService._validate_dye_workshop_choice(
            session, "1", beam_dye, "WS-DY-01",
        ))
    assert ProductionBatchPlanSchema(dye_workshop_code="WS-DY-02").dye_workshop_code == "WS-DY-02"
    assert ScheduleGenerateSchema(dye_workshop_code="WS-DY-02").dye_workshop_code == "WS-DY-02"


def test_operation_log_records_failures_and_redacts_credentials(monkeypatch):
    app = FastAPI()
    handle_exception(app)
    router = APIRouter(route_class=operation_log.OperationLogRoute)
    capture = AsyncMock()
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    monkeypatch.setattr(operation_log, "async_db_session", lambda: AsyncSession(engine))
    monkeypatch.setattr(operation_log.settings, "OPERATION_LOG_RECORD", True)
    monkeypatch.setattr(operation_log.OperationLogService, "create_log_service", capture)

    @router.post("/action/{code}")
    async def action(request: Request, code: int, payload: dict):
        request.scope.update(user_id=92, tenant_id="2", audit_actor_name="审核员")
        if code >= 400:
            raise CustomException(msg="测试失败", status_code=code)
        if code == 201:
            return {"success": False, "msg": "测试业务失败"}
        return {"data": {"access_token": "synthetic-response-secret", "job": "保存成功"}}

    @router.post("/api/v1/auth/login")
    async def login(payload: dict):
        return {"data": {"access_token": "synthetic-response-secret"}}

    @router.post("/database-error")
    async def database_error():
        raise SQLAlchemyError("synthetic-sql-value")

    app.include_router(router)
    with TestClient(app) as client:
        request_data = {"nested": [{"newPassword": "synthetic-request-secret"}], "work": "测试订单"}
        responses = [client.post(f"/action/{code}", json=request_data, headers={
            "Referer": "https://example.test/docs", "X-Forwarded-For": "invalid"
        }) for code in (403, 500, 200, 201)]
        assert [response.status_code for response in responses] == [403, 500, 200, 200]
        assert client.post("/api/v1/auth/login", json=request_data).status_code == 200
        failed = client.post("/database-error")
        assert failed.status_code == 400 and "synthetic-sql-value" not in failed.text
        invalid = client.post("/api/v1/auth/login", json=["synthetic-malformed-credential"])
        assert invalid.status_code == 422 and "synthetic-malformed-credential" not in invalid.text
    asyncio.run(engine.dispose())

    assert capture.await_count == 7
    calls = [call.kwargs for call in capture.await_args_list]
    assert [call["data"].response_code for call in calls] == [403, 500, 200, 200, 200, 400, 422]
    assert all(call["auth"].tenant_id == "2" and call["data"].actor_name == "审核员" for call in calls[:3])
    success_log = calls[2]["data"]
    assert "测试订单" in success_log.request_payload and "synthetic-request-secret" not in success_log.request_payload
    assert "保存成功" in success_log.response_json and "synthetic-response-secret" not in success_log.response_json
    assert calls[3]["data"].status == "1"
    assert calls[4]["data"].request_payload == "{}" and calls[4]["data"].response_json is None


def test_legacy_auth_log_and_structured_payload_are_sanitized_on_read():
    old_form = 'username: test\npassword: synthetic-password'
    old_token = '{"data":{"refresh_token":"synthetic-token"}}'
    log = operation_log.OperationLogService._public_log({
        "request_path": "/api/v1/auth/login", "request_payload": old_form, "response_json": old_token,
    })
    assert log["request_payload"] is None and log["response_json"] is None
    log = operation_log.OperationLogService._public_log({
        "request_path": "/api/v1/system/user", "request_payload": '{"body":{"name":"Operator","password":"synthetic-password"}}',
    })
    assert "Operator" in log["request_payload"] and "synthetic-password" not in log["request_payload"]


def test_audit_route_validates_dates_and_includes_last_microsecond(monkeypatch):
    read = AsyncMock(return_value={})
    monkeypatch.setattr(IntegrationService, "audit_page", read)
    app = FastAPI()
    handle_exception(app)
    app.include_router(IntegrationRouter)
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        user=SimpleNamespace(is_superuser=True), tenant_id="2",
    )
    app.dependency_overrides[db_getter] = lambda: object()
    with TestClient(app) as client:
        path = "/integration/audit"
        assert client.get(path, params={"date_from": "invalid"}).status_code == 422
        assert client.get(path, params={"date_from": "2026-11-18", "date_to": "2026-11-17"}).status_code == 400
        read.assert_not_awaited()
        assert client.get(path, params={"date_from": "2026-11-17", "date_to": "2026-11-17"}).status_code == 200
    search = read.await_args.args[2]
    assert search["date_from"] == datetime(2026, 11, 17)
    assert search["date_to"] == datetime(2026, 11, 17, 23, 59, 59, 999999)


def test_audit_page_tenant_scope_and_multi_role_pagination() -> None:
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with AsyncSession(engine) as session:
                for sql in (
                    "CREATE TABLE sys_user (id int, tenant_id text, name text, username text)",
                    "CREATE TABLE sys_role (id int, tenant_id text, name text)",
                    "CREATE TABLE sys_user_roles (user_id int, role_id int, tenant_id text)",
                    """CREATE TABLE sys_log (id int, tenant_id text, created_id int, created_time text,
                       request_path text, request_method text, description text, response_code int,
                       process_time text, request_payload text, actor_name text, status text)""",
                    "INSERT INTO sys_user VALUES (1,'1','甲','a'),(2,'2','乙','b')",
                    "INSERT INTO sys_role VALUES (1,'1','管理员'),(2,'1','计划员'),(3,'2','跨租户角色')",
                    "INSERT INTO sys_user_roles VALUES (1,1,'1'),(1,2,'1'),(1,3,'1'),(2,3,'2')",
                ):
                    await session.execute(text(sql))
                await session.execute(text("""INSERT INTO sys_log VALUES (
                    :id,:tenant,:user,'2026-11-16','/api/v1/xinlan/customers','POST',:description,
                    :response,'0.01s','{}',:actor,CASE WHEN :id = 1 THEN '1' ELSE '0' END)"""), [
                    {"id": 1, "tenant": "1", "user": 1, "description": "第一条", "response": 200, "actor": "甲"},
                    {"id": 2, "tenant": "1", "user": 1, "description": "第二条", "response": 403, "actor": "甲"},
                    {"id": 3, "tenant": "2", "user": 2, "description": "租户二", "response": 200, "actor": None},
                    {"id": 4, "tenant": "1", "user": 2, "description": "旧日志错标租户", "response": 403, "actor": None},
                ])
                first = await IntegrationService.audit_page(session, "1", {"page_size": 1})
                second = await IntegrationService.audit_page(session, "1", {"page_no": 2, "page_size": 1})
                other = await IntegrationService.audit_page(session, "2")
                empty = await IntegrationService.audit_page(session, "3")
                assert first["total"] == first["metrics"]["total"] == 2
                assert first["metrics"]["denied"] == 1
                assert first["has_next"] and not second["has_next"]
                assert [first["items"][0]["id"], second["items"][0]["id"]] == [2, 1]
                assert second["items"][0]["result"] == "FAILED"
                failed = await IntegrationService.audit_page(session, "1", {"result": "FAILED"})
                assert [item["id"] for item in failed["items"]] == [1]
                assert set(first["items"][0]["role_names"].split("、")) == {"管理员", "计划员"}
                assert [item["id"] for item in other["items"]] == [3]
                assert empty["total"] == 0 and empty["items"] == []
                await session.execute(text("DELETE FROM sys_user WHERE id IN (1, 2)"))
                after_delete = await IntegrationService.audit_page(session, "1")
                assert after_delete["total"] == after_delete["metrics"]["total"] == 2
                assert {item["operator_name"] for item in after_delete["items"]} == {"甲"}
        finally:
            await engine.dispose()

    asyncio.run(run())


@pytest.mark.parametrize("quantity", [0, None])
def test_schedule_generation_rejects_invalid_batch_before_reservations(monkeypatch, quantity) -> None:
    monkeypatch.setattr(ScheduleService, "_release_expired_machine_plan_reservations", AsyncMock())
    monkeypatch.setattr(ScheduleService, "_release_unlocked_formal_state", AsyncMock())
    rows = [{"id": 21, "batch_no": "B-021", "quantity": quantity}]
    monkeypatch.setattr(ScheduleService, "_resolve_merge_groups", AsyncMock(return_value=(rows, {}, {})))
    monkeypatch.setattr(ScheduleService, "_unconfirmed_tail_batch_ids", AsyncMock(return_value=set()))
    yarns = AsyncMock()
    monkeypatch.setattr(ScheduleService, "_fix_batch_yarns", yarns)
    session = SimpleNamespace(scalar=AsyncMock(return_value=True), execute=AsyncMock(return_value=SimpleNamespace(
        mappings=lambda: SimpleNamespace(all=lambda: rows),
    )))
    with pytest.raises(CustomException, match="B-021") as blocked:
        asyncio.run(ScheduleService.generate_plan(session, "1", ScheduleGenerateSchema(), None))
    assert blocked.value.status_code == 400
    yarns.assert_not_awaited()


def test_automatic_schedule_can_assign_workshop_to_database_batch_rows(monkeypatch):
    engine = create_engine("sqlite://")
    with engine.connect() as connection:
        rows = connection.execute(text(
            "SELECT 21 AS id, 'B-021' AS batch_no, 'PO1' AS production_order_no, 5000 AS quantity"
        )).mappings().all()
    engine.dispose()
    resolved = []

    async def resolve(_session, _tenant_id, batches, **_kwargs):
        resolved.extend(batches)
        return batches, [], {}

    stop = CustomException(msg="workshop checked", status_code=409)
    monkeypatch.setattr(ScheduleService, "_release_expired_machine_plan_reservations", AsyncMock())
    monkeypatch.setattr(ScheduleService, "_resolve_merge_groups", resolve)
    monkeypatch.setattr(ScheduleService, "_unconfirmed_tail_batch_ids", AsyncMock(return_value=set()))
    monkeypatch.setattr("app.plugin.module_xinlan.schedule.service.get_json_param", AsyncMock(return_value={}))
    monkeypatch.setattr("app.plugin.module_xinlan.schedule.automatic_scope.lock_automatic_replan_scope",
                        AsyncMock(side_effect=stop))
    workshop = SimpleNamespace(id=5, workshop_code="WS-DY-01")
    session = SimpleNamespace(
        scalar=AsyncMock(return_value=workshop),
        scalars=AsyncMock(return_value=SimpleNamespace(all=lambda: [workshop])),
        execute=AsyncMock(return_value=SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: rows))),
    )
    with pytest.raises(CustomException, match="workshop checked"):
        asyncio.run(ScheduleService.generate_plan(
            session, "1", ScheduleGenerateSchema(production_order_no="PO1", batch_ids=[21],
                                                 dye_workshop_code="WS-DY-01"), None,
            automatic_replan_workshops={},
        ))
    assert resolved[0]["dye_workshop_id_for_schedule"] == 5
    assert "dye_workshop_id_for_schedule" not in rows[0]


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
        ("GET", "/shift-templates/resource-options"): "module_xinlan:calendar:query",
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
        ("GET", "/schedules/mes-dispatches/{dispatch_no}"): "module_xinlan:schedule:query",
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


def test_production_batch_routes_require_business_permissions() -> None:
    """生产批次和产能配置接口分别检查排产权限和资源配置权限。"""

    expected = {
        ("GET", "/production-batches"): "module_xinlan:schedule:query",
        ("GET", "/production-batches/{batch_id}"): "module_xinlan:schedule:query",
        ("GET", "/production-batches/by-order/{production_order_no}/context"): "module_xinlan:schedule:query",
        ("GET", "/production-batches/order-summaries"): "module_xinlan:schedule:query",
        ("GET", "/production-batches/capacity/workshop-efficiency"): "module_xinlan:resource_mapping:query",
        ("PUT", "/production-batches/capacity/workshop-efficiency"): "module_xinlan:resource_mapping:update",
        ("GET", "/production-batches/dye-capacity"): "module_xinlan:resource_mapping:query",
        ("PUT", "/production-batches/dye-capacity/speed"): "module_xinlan:resource_mapping:update",
        ("PUT", "/production-batches/dye-capacity/efficiency"): "module_xinlan:resource_mapping:update",
        ("GET", "/production-batches/weaving-cards"): "module_xinlan:resource_mapping:query",
        ("GET", "/production-batches/weaving-speeds"): "module_xinlan:resource_mapping:query",
        ("PUT", "/production-batches/weaving-speeds"): "module_xinlan:resource_mapping:update",
        ("PUT", "/production-batches/weaving-cards/{source_id}/efficiency"): "module_xinlan:resource_mapping:update",
            ("POST", "/production-batches/by-order/{production_order_no}/confirm"): "module_xinlan:schedule:confirm",
            ("POST", "/production-batches/sync"): "module_xinlan:schedule:query",
            ("POST", "/production-batches/by-order/{production_order_no}/confirm-split-merge"): "module_xinlan:schedule:confirm",
            ("POST", "/production-batches/by-order/{production_order_no}/generate-split-merge-proposals"): "module_xinlan:schedule:generate",
            ("POST", "/production-batches/by-order/{production_order_no}/generate-schedule-chain"): "module_xinlan:schedule:generate",
            ("POST", "/production-batches/by-order/{production_order_no}/confirm-and-generate-schedule-chain"): "module_xinlan:schedule:confirm",
            ("POST", "/production-batches/by-order/{production_order_no}/recalculate-split-merge"): "module_xinlan:schedule:confirm",
            ("POST", "/production-batches/by-order/{production_order_no}/withdraw-chain"): "module_xinlan:schedule:confirm",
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


@pytest.mark.parametrize(
    ("granted", "allowed"),
    [
        (["confirm"], False),
        (["generate"], False),
        (["confirm", "generate"], True),
    ],
)
def test_confirm_and_generate_requires_both_permissions(monkeypatch, granted, allowed) -> None:
    route = next(
        route for route in ProductionBatchRouter.routes
        if route.path.endswith("/confirm-and-generate-schedule-chain")
    )
    permission = next(
        dependency.call for dependency in route.dependant.dependencies
        if type(dependency.call).__name__ == "AuthPermission"
    )
    monkeypatch.setattr(permission, "redis", None)
    role_menus = SimpleNamespace(fetchall=lambda: [(10,)])
    menus = SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [
        SimpleNamespace(permission=f"module_xinlan:schedule:{name}") for name in granted
    ]))
    auth = SimpleNamespace(
        db=SimpleNamespace(execute=AsyncMock(side_effect=[role_menus, menus])),
        user=SimpleNamespace(id=1, is_superuser=False, roles=[SimpleNamespace(id=1, status="0")]),
    )

    if allowed:
        assert asyncio.run(permission(auth)) is auth
    else:
        with pytest.raises(CustomException) as error:
            asyncio.run(permission(auth))
        assert error.value.status_code == 403


@pytest.mark.parametrize(
    ("granted", "allowed"),
    [
        (["confirm"], False),
        (["adjust"], False),
        (["confirm", "adjust"], True),
    ],
)
def test_withdraw_chain_requires_confirm_and_adjust_permissions(monkeypatch, granted, allowed) -> None:
    route = next(
        route for route in ProductionBatchRouter.routes
        if route.path.endswith("/withdraw-chain")
    )
    permission = next(
        dependency.call for dependency in route.dependant.dependencies
        if type(dependency.call).__name__ == "AuthPermission"
    )
    assert permission.require_all is True
    assert permission.permissions == [
        "module_xinlan:schedule:confirm",
        "module_xinlan:schedule:adjust",
    ]
    monkeypatch.setattr(permission, "redis", None)
    role_menus = SimpleNamespace(fetchall=lambda: [(10,)])
    menus = SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [
        SimpleNamespace(permission=f"module_xinlan:schedule:{name}") for name in granted
    ]))
    auth = SimpleNamespace(
        db=SimpleNamespace(execute=AsyncMock(side_effect=[role_menus, menus])),
        user=SimpleNamespace(id=1, is_superuser=False, roles=[SimpleNamespace(id=1, status="0")]),
    )
    if allowed:
        assert asyncio.run(permission(auth)) is auth
    else:
        with pytest.raises(CustomException) as error:
            asyncio.run(permission(auth))
        assert error.value.status_code == 403


def test_equipment_ledger_contains_devices_without_faults_and_respects_tenant() -> None:
    route = next(route for route in EquipmentFaultRouter.routes if route.path.endswith("/devices"))
    permission = next(
        dependency.call for dependency in route.dependant.dependencies
        if type(dependency.call).__name__ == "AuthPermission"
    )
    assert permission.permissions == ["module_xinlan:equipment_fault:query"]

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    with engine.connect() as connection:
        connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS public")
        connection.exec_driver_sql("""
            CREATE TABLE public.xinlan_machine (
                id INTEGER, tenant_id TEXT, machine_code TEXT, machine_name TEXT,
                status TEXT, source_system TEXT, updated_time TEXT, workshop_id INTEGER,
                machine_type TEXT, machine_model TEXT, batch_capacity NUMERIC
            )
        """)
        connection.exec_driver_sql("""
            CREATE TABLE public.xinlan_workshop (id INTEGER, tenant_id TEXT, workshop_name TEXT)
        """)
        connection.exec_driver_sql("""
            INSERT INTO public.xinlan_machine VALUES
                (1, '1', 'P1', '片染机 P1', 'AVAILABLE', 'ERP', NULL, 3, 'DYEING', NULL, 5000),
                (2, '2', 'P1', '其他租户设备', 'AVAILABLE', 'ERP', NULL, 3, 'WEAVING', NULL, 6000)
        """)
        connection.exec_driver_sql("INSERT INTO public.xinlan_workshop VALUES (3, '2', '其他租户车间')")
        db = SimpleNamespace(execute=AsyncMock(side_effect=connection.execute))
        app = FastAPI()
        app.include_router(EquipmentFaultRouter)
        app.dependency_overrides[db_getter] = lambda: db
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
            user=SimpleNamespace(is_superuser=True), tenant_id="1",
        )
        response = TestClient(app).get(route.path)

    assert response.status_code == 200
    assert response.json()["data"] == [{
        "id": 1,
        "machine_code": "P1",
        "machine_name": "片染机 P1",
        "workshop_name": None,
        "status": "AVAILABLE",
        "source_system": "ERP",
        "updated_time": None,
    }]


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
        rowcount = 0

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

    from app.plugin.module_xinlan.equipment.crud import EquipmentFaultCRUD

    async def fake_device_rows(session, tenant_id):
        assert tenant_id == "1"
        return [{"machine_code": "LEDGER-ONLY"}]

    monkeypatch.setattr(ScheduleService, "_plans_out", classmethod(fake_plans_out))
    monkeypatch.setattr(EquipmentFaultCRUD, "get_device_rows", staticmethod(fake_device_rows))
    result = asyncio.run(ScheduleService.overview(_FakeSession(), "1"))

    assert result["plan_ids"] == [21, 12]
    assert result["current_plan"]["id"] == 21
    assert result["plan_count"] == 2
    assert result["task_count"] == 3
    assert result["devices"] == [{"machine_code": "LEDGER-ONLY"}]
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
