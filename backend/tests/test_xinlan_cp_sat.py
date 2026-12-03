from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.plugin.module_xinlan.schedule.service import ScheduleService, cp_model
from app.plugin.module_xinlan.schedule.production_rates import ProductionRates
from app.plugin.module_xinlan.schedule.weaving_rates import weaving_rate_m_per_min


@pytest.mark.skipif(cp_model is None, reason="OR-Tools 未安装")
@pytest.mark.parametrize("floor_seconds", [0, 17])
def test_cp_sat_assigns_batches_without_machine_overlap(floor_seconds):
    now = datetime(2026, 8, 26, 8, 0, tzinfo=timezone.utc)
    machine = SimpleNamespace(id=1, machine_code="WEAVE-01", priority_no=1)
    operation = SimpleNamespace(
        id=10,
        operation_id=100,
        seq_no=1,
        standard_qty=Decimal("100"),
        setup_minutes=0,
        changeover_minutes=0,
        standard_minutes=30,
        min_transfer_minutes=0,
        resource_type="WEAVING",
        quantity_unit="件",
    )
    batches = [
        {"id": 1, "route_id": 7, "product_id": 3, "quantity": Decimal("100"), "material_ready_at": now},
        {"id": 2, "route_id": 7, "product_id": 3, "quantity": Decimal("100"), "material_ready_at": now},
    ]
    mapping = SimpleNamespace(
        product_id=3,
        operation_id=100,
        resource_type="WEAVING",
        resource_code="WEAVE-01",
        mapping_type="ALLOWED",
        status="ACTIVE",
    )

    result = ScheduleService._solve_cp_sat(
        batches,
        {7: [operation]},
        [machine],
        [mapping],
        [],
        [],
        [],
        now,
        start_floor=now + timedelta(seconds=floor_seconds),
    )

    assert result is not None
    first = result[(1, 10)]
    second = result[(2, 10)]
    assert first[0].id == second[0].id == 1
    assert min(first[1], second[1]) >= now + timedelta(seconds=floor_seconds)
    assert first[2] <= second[1] or second[2] <= first[1]
    assert first[2] - first[1] == timedelta(minutes=30)
    assert second[2] - second[1] == timedelta(minutes=30)


@pytest.mark.skipif(cp_model is None, reason="OR-Tools 未安装")
def test_cp_sat_weaving_uses_only_machines_with_a_matching_card():
    now = datetime(2026, 8, 26, 8, 0, tzinfo=timezone.utc)
    machines = [
        SimpleNamespace(id=i, machine_code=code, priority_no=i, actual_capacity=999999)
        for i, code in [(1, "028"), (2, "010")]
    ]
    operation = SimpleNamespace(
        id=10, operation_id=100, seq_no=1, setup_minutes=0, changeover_minutes=0,
        min_transfer_minutes=0, resource_type="MACHINE", quantity_unit="M",
    )
    mappings = [
        SimpleNamespace(
            product_id=3, operation_id=100, resource_type="MACHINE",
            resource_code=m.machine_code, mapping_type="ALLOWED", status="ACTIVE",
        )
        for m in machines
    ]
    batch = {
        "id": 1, "batch_no": "B1", "route_id": 7, "product_id": 3,
        "quantity": Decimal("100"), "material_ready_at": now,
    }
    weaving = ProductionRates({100: "织造"}, {100: {(3, "010"): weaving_rate_m_per_min("500", "50", "100")}})

    result = ScheduleService._solve_cp_sat(
        [batch], {7: [operation]}, machines, mappings, [], [], [], now, production_rates=weaving,
    )

    assert result is not None
    machine, start, end, _ = result[(1, 10)]
    assert machine.machine_code == "010"
    assert end - start == timedelta(minutes=394)


@pytest.mark.skipif(cp_model is None, reason="OR-Tools 未安装")
def test_cp_sat_joint_run_respects_each_batch_dye_workshop():
    now = datetime(2026, 8, 26, 8, 0, tzinfo=timezone.utc)
    machines = [
        SimpleNamespace(id=i, machine_code=f"DYE-{i}", priority_no=i, workshop_id=i)
        for i in (1, 2)
    ]
    operation = SimpleNamespace(
        id=10, operation_id=100, seq_no=1, standard_qty=Decimal("100"),
        setup_minutes=0, changeover_minutes=0, standard_minutes=30, min_transfer_minutes=0,
        resource_type="MACHINE", quantity_unit="件",
    )
    mappings = [
        SimpleNamespace(product_id=3, operation_id=100, resource_type="MACHINE",
                        resource_code=m.machine_code, mapping_type="ALLOWED", status="ACTIVE")
        for m in machines
    ]
    batches = [
        {"id": i, "batch_no": f"B{i}", "route_id": 7, "product_id": 3, "quantity": Decimal("100"),
         "material_ready_at": now, "dye_workshop_id_for_schedule": i}
        for i in (1, 2)
    ]

    result = ScheduleService._solve_cp_sat(
        batches, {7: [operation]}, machines, mappings, [], [], [], now, dye_operation_ids={100},
    )

    assert result is not None
    assert [result[(i, 10)][0].workshop_id for i in (1, 2)] == [1, 2]


@pytest.mark.skipif(cp_model is None, reason="OR-Tools 未安装")
@pytest.mark.parametrize("anchor", ["due", "asap"])
def test_cp_sat_only_shortens_calendar_for_hard_due_dates(monkeypatch, anchor):
    from app.plugin.module_xinlan.schedule.backward import due_end
    from app.plugin.module_xinlan.schedule.policy import solve_policy_stages

    now = datetime(2026, 8, 26, 8, 0, tzinfo=timezone.utc)
    due = now + timedelta(days=2)
    grace_deadline = due_end(due) + timedelta(days=1)
    machine = SimpleNamespace(id=1, machine_code="M1", priority_no=1)
    operation = SimpleNamespace(
        id=10, operation_id=100, seq_no=1, standard_qty=Decimal("100"),
        setup_minutes=0, changeover_minutes=0, standard_minutes=30, min_transfer_minutes=0,
        resource_type="MACHINE", quantity_unit="件",
    )
    mapping = SimpleNamespace(product_id=3, operation_id=100, resource_type="MACHINE",
                              resource_code="M1", mapping_type="ALLOWED", status="ACTIVE")
    batch = {"id": 1, "batch_no": "B1", "route_id": 7, "product_id": 3, "quantity": Decimal("100"),
             "material_ready_at": now, "due_at": due, "customer_level": "A"}
    horizons = []
    solver_budgets = []

    def availability(_machines, _calendars, _templates, _epoch, horizon):
        horizons.append(horizon)
        return {1: [(grace_deadline - timedelta(hours=1), grace_deadline)]}

    monkeypatch.setattr(ScheduleService, "_calendar_availability", staticmethod(availability))
    def solve(model, order_terms, device_objective, seconds, **kwargs):
        solver_budgets.append(seconds)
        return solve_policy_stages(model, order_terms, device_objective, seconds, **kwargs)

    monkeypatch.setattr("app.plugin.module_xinlan.schedule.service.solve_policy_stages", solve)
    result = ScheduleService._solve_cp_sat(
        [batch], {7: [operation]}, [machine], [mapping], [], [], [], now,
        policy={"general": {"placementAnchor": anchor}}, customer_delay_days={"A": 1},
        time_limit_seconds=30,
    )

    assert result is not None
    assert result[(1, 10)][2] <= grace_deadline
    expected = int((grace_deadline - now).total_seconds() // 60) if anchor == "due" else 365 * 24 * 60
    assert horizons == [expected]
    assert solver_budgets == [30]
