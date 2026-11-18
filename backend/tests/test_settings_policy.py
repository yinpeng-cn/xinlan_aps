from types import SimpleNamespace

from ortools.sat.python import cp_model

from app.plugin.module_xinlan.schedule.policy import device_cost_penalties, solve_policy_stages


def test_device_preference_cannot_override_order_priority_or_hard_constraint():
    model = cp_model.CpModel()
    first = model.NewIntVar(0, 10, "first")
    second = model.NewIntVar(0, 10, "second")
    model.Add(first + second >= 8)
    solver, status = solve_policy_stages(model, [first], second * 1000, 2, workers=1)
    assert status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    assert solver.Value(first) == 0
    assert solver.Value(second) == 8


def test_schedule_time_is_prioritized_before_capacity():
    model = cp_model.CpModel()
    choice = model.NewIntVar(0, 1, "choice")
    planned_end = model.NewIntVar(0, 20, "planned_end")
    capacity_minutes = model.NewIntVar(0, 100, "capacity_minutes")
    # choice=0: earlier completion but lower capacity; choice=1: higher capacity
    # but later completion. The schedule time must win.
    model.Add(planned_end == 10 + 10 * choice)
    model.Add(capacity_minutes == 100 - 99 * choice)
    solver, status = solve_policy_stages(
        model,
        [],
        planned_end,
        2,
        workers=1,
        capacity_objective=capacity_minutes,
    )
    assert status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    assert solver.Value(choice) == 0


def test_infeasible_hard_constraints_are_not_offset_by_weights():
    model = cp_model.CpModel()
    x = model.NewIntVar(0, 1, "x")
    model.Add(x > 2)
    _, status = solve_policy_stages(model, [x], -100000 * x, 1, workers=1)
    assert status == cp_model.INFEASIBLE


def test_cost_requires_complete_comparable_data_and_uses_real_duration():
    machines = [SimpleNamespace(id=1, machine_code="A"), SimpleNamespace(id=2, machine_code="B")]
    durations = {1: 60, 2: 120}
    assert device_cost_penalties(machines, durations, {"deviceCosts": {"A": 0}}) == {}
    policy = {"deviceCosts": {"A": 2, "B": 1}, "deviceWeights": {"energy": 5}}
    assert device_cost_penalties(machines, durations, policy) == {1: 600, 2: 600}
    policy["deviceCosts"]["B"] = "nan"
    assert device_cost_penalties(machines, durations, policy) == {}


def test_cost_disabled_does_not_invent_a_difference():
    machines = [SimpleNamespace(id=1, machine_code="A")]
    assert device_cost_penalties(machines, {1: 60}, {"deviceCosts": {"A": 9}, "deviceWeights": {"energy": 0}}) == {1: 0}


def scheduler_fixture():
    from datetime import datetime, timedelta, timezone
    from app.plugin.module_xinlan.schedule.service import ScheduleService
    now = datetime(2026, 11, 3, tzinfo=timezone.utc)
    op = SimpleNamespace(id=10, operation_id=100, seq_no=1, resource_type='MACHINE',
        quantity_unit='M', rate_m_per_min=1, setup_minutes=0, changeover_minutes=0, min_transfer_minutes=0)
    machines = [SimpleNamespace(id=i,machine_code=f'TEST-{i}',batch_capacity=1000,actual_capacity=0) for i in (1,2)]
    mappings = [SimpleNamespace(product_id=1,operation_id=100,resource_type='MACHINE',resource_code=m.machine_code,
        status='ACTIVE',mapping_type='ALLOWED',min_batch_qty=None) for m in machines]
    batches = [dict(id=i,route_id=1,product_id=1,batch_no=f'TEST-{i}',quantity=60,material_ready_at=None,
        due_at=now+timedelta(days=10),customer_level=grade) for i,grade in [(1,'C'),(2,'S')]]
    return ScheduleService,now,op,machines,mappings,batches


def test_actual_scheduler_respects_order_priority_and_locked_windows():
    from datetime import timedelta
    service,now,op,machines,mappings,batches = scheduler_fixture()
    locked = SimpleNamespace(id=99,machine_id=1,start_at=now,end_at=now+timedelta(minutes=30))
    result = service._solve_cp_sat(batches,{1:[op]},machines[:1],mappings[:1],[locked],[],[],now)
    assert result is not None
    assert result[(2,10)][1] >= locked.end_at
    assert result[(2,10)][2] <= result[(1,10)][1]


def test_actual_scheduler_uses_maintained_cost_after_order_stage():
    service,now,op,machines,mappings,batches = scheduler_fixture()
    policy={'deviceWeights':{'completion':0,'capacity':0,'setup':0,'load':0,'energy':100},'deviceCosts':{'TEST-1':100,'TEST-2':0}}
    result=service._solve_cp_sat(batches[:1],{1:[op]},machines,mappings,[],[],[],now,policy=policy)
    assert result is not None
    assert result[(1,10)][0].id == 2
