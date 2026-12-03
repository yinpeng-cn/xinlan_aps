import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

import app.plugin.module_xinlan.production_batch.service as production_batch_service_module
from app.plugin.module_xinlan.production_batch.schema import ProductionBatchPlanSchema
from app.plugin.module_xinlan.production_batch.service import ProductionBatchService
from app.plugin.module_xinlan.schedule.service import ScheduleService


ORDER_NO = "MW261788-05"
FULL_BATCH_ID = 3136
OWN_TAIL_ID = 3137
EXTERNAL_TAIL_ID = 4137
OWNER_OTHER_BATCH = 4200


def _context() -> dict:
    return {
        "production_order_no": ORDER_NO,
        "production_order_id": 1788,
        "batch_capacity": 3136,
        "batches": [
            {"id": FULL_BATCH_ID, "quantity": 3136, "status": "READY"},
            {"id": OWN_TAIL_ID, "quantity": 162, "status": "READY"},
        ],
        "scheme_history": [],
    }


def _merge_rows() -> list[dict]:
    return [
        {"proposal_no": "MERGE-01", "production_order_no": ORDER_NO, "quantity": 162},
        {"proposal_no": "MERGE-01", "production_order_no": "MW261788-06", "quantity": 162},
    ]


def _merged_plan(plan_id: int = 91) -> dict:
    return {
        "id": plan_id,
        "summary": {
            "merge_groups": [{
                "proposal_no": "MERGE-01",
                "members": [
                    {"production_order_no": ORDER_NO, "quantity": 162},
                    {"production_order_no": "MW261788-06", "quantity": 162},
                ],
            }],
        },
    }


def _configure(monkeypatch, *, existing_plan=None, generated_plan=None):
    context = _context()
    session = SimpleNamespace(
        execute=AsyncMock(return_value=SimpleNamespace(
            mappings=lambda: SimpleNamespace(all=lambda: _merge_rows()),
        )),
        flush=AsyncMock(),
    )
    monkeypatch.setattr(ProductionBatchService, "get_order_context", AsyncMock(side_effect=[context, context, context]))
    monkeypatch.setattr(ProductionBatchService, "_validate_dye_workshop_choice", AsyncMock())
    monkeypatch.setattr(ProductionBatchService, "_all_active_batches_locked", staticmethod(lambda _: False))
    monkeypatch.setattr(ProductionBatchService, "_latest_plan_for_current_batches", AsyncMock(return_value=existing_plan))
    monkeypatch.setattr(ProductionBatchService, "_remove_excluded_trial_tasks", AsyncMock())
    monkeypatch.setattr(ProductionBatchService, "_record_chain_generation", AsyncMock(return_value={"status": "已确认"}))
    monkeypatch.setattr(ProductionBatchService, "refresh_merge_proposals_for_pending_orders", AsyncMock())
    monkeypatch.setattr(production_batch_service_module, "assert_order_budget", AsyncMock())
    monkeypatch.setattr(ScheduleService, "try_acquire_formal_schedule_lock", AsyncMock())
    generate = AsyncMock(return_value=generated_plan or _merged_plan())
    monkeypatch.setattr(ScheduleService, "generate_plan", generate)
    return session, generate


def test_merge_entry_includes_own_tail_in_generation_and_confirmation(monkeypatch) -> None:
    session, generate = _configure(monkeypatch)

    result = asyncio.run(ProductionBatchService.generate_schedule_chain(
        session, "1", ORDER_NO,
        ProductionBatchPlanSchema(tail_option="merge", merge_proposal_id=7, batch_capacity=3136),
        None,
        context=_context(),
    ))

    request = generate.await_args
    assert request.args[2].batch_ids == [FULL_BATCH_ID, OWN_TAIL_ID]
    assert request.kwargs["pending_unconfirmed_tail_ids"] == {OWN_TAIL_ID}
    assert request.kwargs["pending_tail_decision_scope_ids"] == {FULL_BATCH_ID, OWN_TAIL_ID}
    assert result["generated_batch_ids"] == [FULL_BATCH_ID, OWN_TAIL_ID]


def test_automatic_schedule_includes_overview_chains_and_merge_members(monkeypatch) -> None:
    plan = _merged_plan()
    plan["tasks"] = [{"batch_id": OWN_TAIL_ID, "batch_ids": [OWN_TAIL_ID, EXTERNAL_TAIL_ID]}]
    session, generate = _configure(monkeypatch, existing_plan=plan, generated_plan=plan)
    monkeypatch.setattr(
        "app.plugin.module_xinlan.schedule.automatic_scope.load_automatic_replan_scope",
        AsyncMock(return_value=({OWNER_OTHER_BATCH: "DYE-WORKSHOP-02"}, {5000})),
    )

    result = asyncio.run(ProductionBatchService.generate_schedule_chain(
        session, "1", ORDER_NO,
        ProductionBatchPlanSchema(tail_option="merge", merge_proposal_id=7, batch_capacity=3136),
        None, include_overview_chains=True, context=_context(),
    ))

    request = generate.await_args
    assert request.args[2].batch_ids == [FULL_BATCH_ID, OWN_TAIL_ID, OWNER_OTHER_BATCH]
    assert request.kwargs["automatic_replan_workshops"] == {OWNER_OTHER_BATCH: "DYE-WORKSHOP-02"}
    assert request.kwargs["automatic_replan_frozen_ids"] == {5000}
    assert result["generated_batch_ids"] == [FULL_BATCH_ID, OWN_TAIL_ID, EXTERNAL_TAIL_ID, OWNER_OTHER_BATCH]
    assert not result["reused"]


@pytest.mark.parametrize(
    ("existing_plan", "should_reuse"),
    [
        ({"id": 90, "summary": {"merge_groups": []}}, False),
        (_merged_plan(92), True),
    ],
    ids=["old-independent-trial-is-replanned", "matching-merge-trial-is-reused"],
)
def test_merge_entry_reuses_only_trial_with_the_selected_merge(monkeypatch, existing_plan, should_reuse) -> None:
    session, generate = _configure(monkeypatch, existing_plan=existing_plan)

    result = asyncio.run(ProductionBatchService.generate_schedule_chain(
        session, "1", ORDER_NO,
        ProductionBatchPlanSchema(tail_option="merge", merge_proposal_id=7, batch_capacity=3136),
        None,
        context=_context(),
    ))

    assert bool(result["reused"]) is should_reuse
    assert generate.await_count == (0 if should_reuse else 1)
    if should_reuse:
        assert result["plan"]["id"] == 92


@pytest.mark.parametrize("tail_option", ["pool", "unplanned"])
def test_pool_and_unplanned_keep_tail_out_of_generation_scope(monkeypatch, tail_option) -> None:
    session, generate = _configure(
        monkeypatch,
        generated_plan={"id": 93, "summary": {"merge_groups": []}},
    )

    result = asyncio.run(ProductionBatchService.generate_schedule_chain(
        session, "1", ORDER_NO,
        ProductionBatchPlanSchema(tail_option=tail_option, batch_capacity=3136),
        None,
        context=_context(),
    ))

    request = generate.await_args
    assert request.args[2].batch_ids == [FULL_BATCH_ID]
    assert request.kwargs["pending_unconfirmed_tail_ids"] == {OWN_TAIL_ID}
    assert result["generated_batch_ids"] == [FULL_BATCH_ID]


def test_resolve_merge_with_eight_full_batches_and_two_equal_tails():
    def batch(batch_id, order_id, quantity):
        return dict(id=batch_id, production_order_id=order_id, quantity=quantity,
                    product_id=20, route_id=42559)

    anchor = [batch(i, 1, 3136) for i in range(1, 9)] + [batch(OWN_TAIL_ID, 1, 162)]
    source = batch(EXTERNAL_TAIL_ID, 2, 162)
    proposal = [
        dict(proposal_id=7, proposal_no="MERGE-01", operation_id=30, total_quantity=324,
             production_order_id=order_id, member_quantity=162)
        for order_id in (1, 2)
    ]
    proposals, source_batches, operations = Mock(), Mock(), Mock()
    proposals.mappings.return_value.all.return_value = proposal
    source_batches.mappings.return_value.all.return_value = [source]
    operations.scalars.return_value.all.return_value = [SimpleNamespace(route_id=42559, operation_id=30)]
    session = SimpleNamespace(execute=AsyncMock(side_effect=[proposals, source_batches, operations]))

    expanded, groups, by_batch = asyncio.run(ScheduleService._resolve_merge_groups(session, "1", anchor))

    assert expanded == [*anchor, source]
    assert len(groups) == 1
    assert groups[0]["total_qty"] == 324
    assert set(by_batch) == {OWN_TAIL_ID, EXTERNAL_TAIL_ID}

def test_batch_refresh_keeps_candidate_order_and_rechecks_stale_drafts(monkeypatch):
    pending = [
        {"production_order_no": f"ORDER-{i}", "has_existing_proposal": i == 2}
        for i in range(101)
    ]
    sources = [{"target_order_no": "ORDER-1", "member_order_id": i} for i in (9, 4)]
    pending_result = Mock()
    pending_result.mappings.return_value.all.return_value = pending
    first_page, second_page = Mock(), Mock()
    first_page.mappings.return_value = iter(sources)
    last_source = {"target_order_no": "ORDER-100", "member_order_id": 12}
    second_page.mappings.return_value = iter([last_source])
    session = SimpleNamespace(execute=AsyncMock(side_effect=[pending_result, first_page, second_page]))
    refresh = AsyncMock(return_value=1)
    monkeypatch.setattr(ProductionBatchService, "refresh_merge_proposals", refresh)
    monkeypatch.setattr(production_batch_service_module, "_read_batch_rules", AsyncMock(return_value={}))

    count = asyncio.run(ProductionBatchService.refresh_merge_proposals_for_pending_orders(session, "1", None))

    assert count == 3
    assert [(call.args[2], call.kwargs["source_rows"]) for call in refresh.await_args_list] == [
        ("ORDER-1", sources), ("ORDER-2", []), ("ORDER-100", [last_source]),
    ]
    assert [len(call.args[1]["order_nos"]) for call in session.execute.await_args_list[1:]] == [100, 1]
