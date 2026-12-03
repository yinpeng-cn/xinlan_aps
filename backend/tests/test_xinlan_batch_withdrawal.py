from datetime import datetime, timezone

from app.plugin.module_xinlan.production_batch.order_withdrawal import _withdrawn_snapshot
from app.plugin.module_xinlan.production_batch.production_stage import production_stage_from_facts
from app.plugin.module_xinlan.production_batch.schema import ProductionBatchWithdrawSchema


def test_withdrawal_payload_uses_order_as_scope():
    assert ProductionBatchWithdrawSchema(reason="撤回").plan_id is None
    assert ProductionBatchWithdrawSchema(reason="撤回", plan_id=7, batch_ids=[20]).plan_id == 7


def test_withdrawal_snapshot_keeps_peer_independent_batches_and_other_pool_tails():
    shared = {"id": 20, "no": "P09", "qty": 160, "chainId": "shared", "status": "已合缸"}
    independent = {"id": 30, "no": "P01", "qty": 500, "chainId": "individual", "status": "已生成链路"}
    pool = {"id": 40, "no": "P10", "qty": 100, "status": "waiting"}
    snapshot = {"batches": [shared, independent], "tailBatches": [shared, pool], "unplannedAfter": 0}
    batches = [{"id": 20, "batch_no": "P09", "source_plan_no": None}]
    now = datetime(2026, 12, 3, tzinfo=timezone.utc)

    peer = _withdrawn_snapshot(snapshot, batches, False, now, "撤回", 1)
    assert peer["status"] == "有效"
    assert peer["batches"] == [independent]
    assert peer["tailBatches"] == [pool]
    assert peer["lockedQty"] == 500
    assert peer["unplannedAfter"] == 160
    assert _withdrawn_snapshot(peer, batches, False, now, "撤回", 1) is None

    order = _withdrawn_snapshot(snapshot, batches, True, now, "撤回", 1)
    assert order["status"] == "已撤销"
    assert order["batches"] == [shared, independent]
    assert order["tailBatches"] == [shared, pool]
    assert order["lockedQty"] == 0
    assert snapshot["batches"] == [shared, independent]


def test_withdrawal_stage_respects_remaining_production():
    assert production_stage_from_facts({}) == "待确认"
    assert production_stage_from_facts({"has_withdrawal": True}) == "待排产"
    assert production_stage_from_facts({"has_withdrawal": True, "formal_task_count": 1}) == "已排产"
