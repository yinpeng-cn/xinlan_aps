import asyncio
from contextlib import nullcontext
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.core.exceptions import CustomException
from app.plugin.module_xinlan.production_batch.schema import (
    ProductionBatchConfirmSchema,
    ProductionBatchPlanSchema,
)
from app.plugin.module_xinlan.production_batch.service import ProductionBatchService
from app.plugin.module_xinlan.readiness.service import ReadinessService
from app.plugin.module_xinlan.schedule.fallback_rules import configured_minutes
from app.plugin.module_xinlan.schedule.schema import ScheduleConfirmSchema, ScheduleGenerateSchema
from app.plugin.module_xinlan.schedule.service import ScheduleService
from app.plugin.module_xinlan.schedule.yarn_contract import assess_yarn_supply


@pytest.mark.parametrize('value,expected', [(None, 480), ('', 480), (0, 0), ('0', 0), (120, 120)])
def test_compatible_minutes_distinguish_missing_from_zero(value, expected):
    assert configured_minutes(value, 480)[0] == expected


@pytest.mark.parametrize('value', [-1, 'bad', 'NaN', 'Infinity', 1.5, True])
def test_invalid_minutes_never_fall_back(value):
    with pytest.raises(CustomException): configured_minutes(value, 480)


def test_yarn_supply_missing_is_hard_shortage_is_risk():
    assert assess_yarn_supply([])['state'] == 'bad'
    y = dict(material_code='BATCH-YARN', requirement_known=True, inventory_data_synced=True, has_shortage=False)
    assert assess_yarn_supply([y])['state'] == 'ok'
    assert assess_yarn_supply([{**y, 'inventory_data_synced': False}])['level'] == 'hard'
    assert assess_yarn_supply([{**y, 'requirement_known': False}])['state'] == 'bad'
    assert assess_yarn_supply([{**y, 'has_shortage': True, 'shortage_qty': 2}])['level'] == 'soft'
    arrival_covered = {**y, 'has_shortage': False, 'has_spot_shortage': True, 'spot_shortage_qty': 10, 'inbound_qty': 10}
    assert assess_yarn_supply([arrival_covered])['state'] == 'warn'


class Result:
    def __init__(self, value): self.value = value
    def mappings(self): return self
    def first(self): return self.value


class Session:
    def __init__(self, value): self.value = value; self.params = []
    async def execute(self, query, params): self.params.append(params); return Result(self.value)


def test_formal_version_is_independent_from_current_order_binding():
    session = Session(dict(route_code='ERP', route_version='V1', status='INACTIVE'))
    result = asyncio.run(ReadinessService._check_tech(session, 't', dict(formal_route_id=7)))
    assert result['state'] == 'ok' and session.params == [dict(tenant_id='t', route_id=7)]


def test_missing_formal_version_remains_blocked():
    result = asyncio.run(ReadinessService._check_tech(Session(None), 't', dict(formal_route_id=7)))
    assert result['state'] == 'bad'


def test_trial_still_requires_active_bound_route():
    binding = dict(route_id=7, route_code='ERP', route_version='V1', binding_route_version='V1', route_status='INACTIVE')
    result = asyncio.run(ReadinessService._check_tech(Session(binding), 't', dict(production_order_id=1, production_order_no='O')))
    assert result['state'] == 'bad'


@pytest.mark.parametrize('plan_status,task_statuses,routes,expected', [
    ('CONFIRMED', ['SCHEDULED', 'RUNNING'], [7, 7], 7),
    ('TRIAL', ['SCHEDULED', 'RUNNING'], [7, 7], None),
    ('CONFIRMED', ['SCHEDULED', 'PLANNED'], [7, 7], None),
    ('CONFIRMED', ['SCHEDULED', 'CANCELLED'], [7, 7], None),
    ('CONFIRMED', ['SCHEDULED', 'RUNNING'], [7, 8], None),
    ('CONFIRMED', ['SCHEDULED', 'RUNNING'], [7, None], None),
    ('CONFIRMED', [], [], None),
])
def test_only_consistent_formal_tasks_retain_route(plan_status, task_statuses, routes, expected):
    tasks = [dict(kind=kind, status=status, task_route_id=route, lock_state='LOCKED')
           for kind, status, route in zip(['dye', 'weave'], task_statuses, routes)]
    assert ReadinessService._formal_route_id(dict(status=plan_status), tasks) == expected


def test_unlocked_scheduled_task_does_not_retain_formal_route():
    tasks = [dict(kind='dye', status='SCHEDULED', task_route_id=7, lock_state='UNLOCKED'),
             dict(kind='weave', status='RUNNING', task_route_id=7, lock_state='LOCKED')]
    assert ReadinessService._formal_route_id(dict(status='CONFIRMED'), tasks) is None


def test_generate_does_not_touch_existing_plan_while_formal_schedule_owns_lock(monkeypatch):
    release = AsyncMock()
    monkeypatch.setattr(ScheduleService, "_release_expired_machine_plan_reservations", release)
    session = SimpleNamespace(scalar=AsyncMock(return_value=False))

    with pytest.raises(CustomException, match="排产操作正在处理") as exc:
        asyncio.run(ScheduleService.generate_plan(session, "tenant-a", ScheduleGenerateSchema(), None))

    assert exc.value.status_code == 409
    session.scalar.assert_awaited_once()
    lock_sql, params = session.scalar.await_args.args
    assert "pg_try_advisory_xact_lock" in str(lock_sql)
    assert params == {"key": "formal-schedule:tenant-a"}
    release.assert_not_awaited()


def test_formal_schedule_takes_lock_before_writing_resource_reservations(monkeypatch):
    session = SimpleNamespace(begin_nested=nullcontext, execute=AsyncMock())

    async def release_expired(session, tenant_id):
        session.execute.assert_awaited_once()
        lock_sql, params = session.execute.await_args.args
        assert "pg_advisory_xact_lock" in str(lock_sql)
        assert params == {"key": f"formal-schedule:{tenant_id}"}

    result = {"id": 1, "status": "CONFIRMED"}
    monkeypatch.setattr(ScheduleService, "_release_expired_machine_plan_reservations", release_expired)
    monkeypatch.setattr(ScheduleService, "_confirm_plan_transaction", AsyncMock(return_value=result))

    assert asyncio.run(ScheduleService.confirm_plan(session, "tenant-a", 1, ScheduleConfirmSchema(), None)) == result


@pytest.mark.parametrize("method,schema", [
    ("confirm_split_merge", ProductionBatchConfirmSchema),
    ("generate_schedule_chain", ProductionBatchPlanSchema),
])
def test_production_batch_operations_respect_formal_schedule_lock(method, schema, monkeypatch):
    load_order = AsyncMock()
    monkeypatch.setattr(ProductionBatchService, "get_order_context", load_order)
    session = SimpleNamespace(execute=AsyncMock(), scalar=AsyncMock(return_value=False))
    with pytest.raises(CustomException) as conflict:
        asyncio.run(getattr(ProductionBatchService, method)(session, "t", "PO-1", schema.model_construct(), None))
    assert conflict.value.status_code == 409
    assert session.scalar.await_args.args[1] == {"key": "formal-schedule:t"}
    load_order.assert_not_awaited()


def test_merge_groups_skip_old_accepted_full_batch_and_over_capacity_tail():
    batches = [
        {"id": batch_id, "production_order_id": order_id, "quantity": quantity, "product_id": 7, "route_id": 8}
        for batch_id, order_id, quantity in [(10, 1, 5600), (11, 1, 600), (20, 2, 100), (30, 3, 5001), (40, 4, 5000)]
    ]
    accepted = [
        {
            "proposal_id": proposal_id, "proposal_no": f"MERGE-{proposal_id}", "operation_id": 9,
            "total_quantity": tail + source, "production_order_id": order_id, "member_quantity": quantity,
        }
        for proposal_id, source_id, tail, source in [(1, 2, 5600, 100), (2, 3, 600, 5001), (3, 4, 600, 5000)]
        for order_id, quantity in [(1, tail), (source_id, source)]
    ]
    session = SimpleNamespace(execute=AsyncMock(side_effect=[
        SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: accepted)),
        SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [SimpleNamespace(route_id=8, operation_id=9)])),
    ]))

    _, groups, group_by_batch = asyncio.run(ScheduleService._resolve_merge_groups(
        session, "t", batches, {10: Decimal(0), 11: Decimal(5600)},
    ))

    assert [group["proposal_id"] for group in groups] == [3]
    assert set(group_by_batch) == {11, 40}


@pytest.mark.parametrize("merged_quantity", [None, 5601, 5600])
def test_confirmed_chain_records_history_only_when_requested_tail_actually_merges(monkeypatch, merged_quantity):
    order = {
        "production_order_id": 1, "production_order_no": "PO-1", "batch_capacity": 5600,
        "production_order": {"quantity": 6200},
        "batches": [
            {"id": 10, "batch_no": "P01", "quantity": 5600, "status": "READY"},
            {"id": 11, "batch_no": "P02", "quantity": 600, "status": "READY"},
        ],
    }
    plan = {"id": 100, "summary": {"merge_groups": []}}
    if merged_quantity is not None:
        plan["summary"]["merge_groups"].append({
            "total_quantity": merged_quantity,
            "members": [{"production_order_no": "PO-1", "batch_no": "P02"}],
        })
    session = SimpleNamespace(execute=AsyncMock(), scalar=AsyncMock(return_value=True))
    generate = AsyncMock(return_value=plan)
    record = AsyncMock(return_value={"capacity": 5600})
    monkeypatch.setattr("app.plugin.module_xinlan.production_batch.service.assert_order_budget", AsyncMock())
    monkeypatch.setattr(ProductionBatchService, "get_order_context", AsyncMock(return_value=order))
    monkeypatch.setattr(ProductionBatchService, "_latest_plan_for_current_batches", AsyncMock(return_value=None))
    monkeypatch.setattr(ProductionBatchService, "_record_chain_generation", record)
    monkeypatch.setattr(ProductionBatchService, "refresh_merge_proposals_for_pending_orders", AsyncMock())
    monkeypatch.setattr(ScheduleService, "generate_plan", generate)

    request = ProductionBatchPlanSchema(tail_option="merge")
    if merged_quantity == 5600:
        result = asyncio.run(ProductionBatchService.generate_schedule_chain(session, "t", "PO-1", request, None))
        assert result["generated_batch_ids"] == [10, 11]
        assert record.await_args.args[-2].batch_capacity == Decimal(5600)
    else:
        with pytest.raises(CustomException, match="未能按本轮尾量及单批容量生成合缸链路") as error:
            asyncio.run(ProductionBatchService.generate_schedule_chain(session, "t", "PO-1", request, None))
        assert error.value.status_code == 409
        record.assert_not_awaited()
    assert generate.await_args.kwargs["merge_capacity_limits"] == {10: Decimal(0), 11: Decimal(5600)}
