import pytest

from app.plugin.module_xinlan.production_batch.production_stage import production_stage_from_facts
from app.plugin.module_xinlan.production_batch.service import _withdraw_block_reason, _withdraw_task_scope


def test_shared_withdrawal_includes_members_independent_operations():
    links = [(1, 10), (2, 10), (2, 20), (3, 20), (4, 30)]
    rows = [{"task_id": task, "batch_id": batch} for task, batch in links]
    for selected_batch in (10, 20):
        assert _withdraw_task_scope(rows, {selected_batch}) == ([1, 2, 3], {10, 20})


@pytest.mark.parametrize("peer_status, reports, dispatches, blocked", [
    ("SCHEDULED", 0, 0, False),
    ("RUNNING", 0, 0, True),
    ("SCHEDULED", 1, 0, True),
    ("SCHEDULED", 0, 1, True),
])
def test_shared_withdrawal_checks_peer_execution(peer_status, reports, dispatches, blocked):
    rows = [
        {"batch_id": batch, "production_order_id": order, "task_status": status,
         "batch_status": "SCHEDULED", "lock_state": "LOCKED"}
        for batch, order, status in [(10, 1, "SCHEDULED"), (20, 2, peer_status)]
    ]
    reason = _withdraw_block_reason(
        plan_status="CONFIRMED", active_plan_ids={7}, plan_id=7, task_rows=rows,
        report_count=reports, dispatch_count=dispatches, expected_batch_ids={10, 20},
        required_batch_ids={10}, latest_audit_is_selected=True,
    )
    assert bool(reason) == blocked


def test_withdrawal_stage_respects_remaining_production():
    assert production_stage_from_facts({}) == "待确认"
    assert production_stage_from_facts({"has_withdrawal": True}) == "待排产"
    assert production_stage_from_facts({"has_withdrawal": True, "formal_task_count": 1}) == "已排产"
