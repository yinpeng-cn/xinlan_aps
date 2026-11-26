from copy import deepcopy
from decimal import Decimal

from app.plugin.module_xinlan.production_batch.history_projection import project_history
from app.plugin.module_xinlan.production_batch.service import ProductionBatchService


def test_merge_tail_uses_only_quantity_outside_existing_chains():
    order = {
        "production_order": {"quantity": 28600},
        "batches": [{"id": 1, "batch_no": "P01", "quantity": 6200, "status": "READY"}],
        "scheme_history": [{"batches": [{"no": "P01", "status": "已生成链路", "chainId": "CHAIN-1"}]}],
    }
    # Remaining 22,400 m fills four 5,600 m batches. P01 is linked even though it is still READY.
    assert ProductionBatchService._tail_quantity(order, Decimal(5600)) == 0


def context():
    tail = {"no": "PB-MW262018-P01", "qty": 1058, "status": "waiting", "chainId": ""}
    return {
        "scheme_history": [
            {
                "status": "有效",
                "lockedQty": 2442,
                "poolAdded": 1058,
                "batches": [
                    {
                        "no": "ZL261120005",
                        "qty": 2442,
                        "status": "已生成链路",
                        "chainId": "DB-LINK-489-77",
                    },
                    {**tail, "status": "待合缸"},
                ],
                "tailBatches": [tail],
            }
        ],
        "tail_batches": [tail],
    }


def rows():
    return [
        {
            "id": 77,
            "batch_no": "PB-MW262018-P02",
            "source_plan_no": "ZL261120005",
            "quantity": 2442,
            "plan_id": 489,
            "peers": [],
        },
        {
            "id": 83,
            "batch_no": "PB-MW262018-P01",
            "source_plan_no": None,
            "quantity": 1058,
            "plan_id": 491,
            "merge_id": "MERGE-MW262019-G1",
            "primary_batch_id": 84,
            "peers": [{"id": 84, "no": "PB-MW262019-P01", "qty": 1000, "order": "MW262019"}],
        },
    ]


def test_old_number_and_consumed_source_tail_show_actual_current_chain_without_mutating_audit():
    original = context()
    before = deepcopy(original)
    actual = project_history(original, rows())
    normal, tail = actual["scheme_history"][0]["batches"]
    assert normal["no"] == "PB-MW262018-P02"
    assert tail["status"] == "已合缸" and tail["chainId"] == "DB-LINK-491-84"
    assert tail["memberChainId"] == "DB-LINK-491-83"
    assert tail["mergeTotal"] == 2058
    assert actual["tail_batches"][0]["status"] == "merged"
    assert actual["tail_batches"][0]["mergedWith"] == [
        {"order": "MW262019", "batch": "PB-MW262019-P01", "qty": 1000}
    ]
    assert actual["tail_batches"][0]["mergeId"] == "MERGE-MW262019-G1"
    assert actual["scheme_history"][0]["lockedQty"] == 3500
    assert original == before


def test_no_active_chain_does_not_invent_merge_or_consume_waiting_tail():
    current = rows()
    current[1]["plan_id"] = None
    current[1]["peers"] = []
    actual = project_history(context(), current)
    assert actual["tail_batches"][0]["status"] == "waiting"
    assert actual["scheme_history"][0]["lockedQty"] == 2442


def test_replaced_merge_with_active_solo_chain_clears_old_merge_metadata():
    current = rows()
    current[1]["peers"] = []
    original = context()
    original["tail_batches"][0].update(status="merged", mergeId="old", mergeTotal=9999)
    actual = project_history(original, current)
    assert actual["tail_batches"][0]["status"] == "independent"
    assert "mergeId" not in actual["tail_batches"][0]


def test_source_provenance_and_cancelled_history_are_preserved():
    original = context()
    original["source_plan_no"] = "ZL261120005"
    original["scheme_history"][0]["status"] = "已撤销"
    actual = project_history(original, rows())
    assert actual["source_plan_no"] == "ZL261120005"
    assert actual["scheme_history"][0]["lockedQty"] == 2442


def test_partial_carry_snapshot_recovers_only_same_plan_live_order_batches():
    original = {
        "batches": [{"batch_no": "PB-MW262019-P02"}],
        "scheme_history": [{"planId": 491, "status": "有效", "batches": [], "lockedQty": 5000}],
        "tail_batches": [],
    }
    current = [
        {
            "id": 78,
            "batch_no": "PB-MW262019-P02",
            "source_plan_no": "ZL261120006",
            "quantity": 4000,
            "plan_id": 491,
            "peers": [],
        }
    ]
    actual = project_history(original, current)
    assert actual["scheme_history"][0]["batches"][0]["no"] == "PB-MW262019-P02"
    assert actual["scheme_history"][0]["lockedQty"] == 4000
    current[0]["plan_id"] = 999
    assert project_history(original, current)["scheme_history"][0]["batches"] == []


def test_merged_source_is_already_linked_and_cannot_be_split_again():
    original = context()
    original["batches"] = [
        {"id": 83, "batch_no": "PB-MW262018-P01"},
        {"id": 77, "batch_no": "PB-MW262018-P02"},
    ]
    projected = project_history(original, rows())
    assert ProductionBatchService._historical_linked_batch_ids(projected) == {77, 83}


def test_both_orders_share_primary_chain_but_keep_member_quantity_and_identity():
    source = project_history(context(), rows())["tail_batches"][0]
    partner_context = {
        "tail_batches": [
            {
                "no": "PB-MW262019-P01",
                "qty": 1000,
                "status": "merged",
            }
        ],
        "scheme_history": [],
    }
    partner_rows = [
        {
            "id": 84,
            "batch_no": "PB-MW262019-P01",
            "source_plan_no": None,
            "quantity": 1000,
            "plan_id": 491,
            "primary_batch_id": 84,
            "merge_id": "MERGE-MW262019-G1",
            "peers": [{"id": 83, "no": "PB-MW262018-P01", "qty": 1058, "order": "MW262018"}],
        }
    ]
    partner = project_history(partner_context, partner_rows)["tail_batches"][0]
    assert source["chainId"] == partner["chainId"] == "DB-LINK-491-84"
    assert source["mergeTotal"] == partner["mergeTotal"] == 2058
    assert source["qty"] == 1058 and partner["qty"] == 1000
    assert source["mergedWith"][0]["batch"] == partner["no"]
    assert partner["mergedWith"][0]["batch"] == source["no"]
