import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.plugin.module_xinlan.schedule.service import ScheduleService
from app.plugin.module_xinlan.schedule.preparation_windows import preparation_windows


def test_preview_uses_confirmation_order_and_restores_previous_axes(monkeypatch):
    machine = SimpleNamespace(id=1, machine_code="W1", machine_type="WEAVE", machine_name="")
    result = SimpleNamespace(all=lambda: [machine])
    session = SimpleNamespace(scalars=AsyncMock(return_value=result))
    now = datetime.now(timezone.utc)
    def task(task_id, name):
        return SimpleNamespace(id=task_id, task_no=name, machine_id=1, start_at=now, end_at=now,
            beam_id=90, beam_ids=[90], beam_demand_qty=1, reed_specification="old", reed_required_qty=1)
    tasks = [task(1, "Z"), task(2, "A")]
    observed = []

    async def choose(_session, _tenant, current, _machine, **kwargs):
        observed.append((current.id, set(kwargs["blocked_resource_codes"])))
        current.beam_id, current.beam_ids, current.beam_demand_qty = current.id, [current.id], 1
        return [("BEAM", str(current.id))]

    async def allocations(_session, _tenant, current):
        return [("A", current.id, "M")]

    monkeypatch.setattr(ScheduleService, "_task_support_resources", choose)
    monkeypatch.setattr(ScheduleService, "_selected_beam_allocations", allocations)
    selected, ids = asyncio.run(ScheduleService._preview_weaving_allocations(session, "t", tasks))
    assert observed == [(1, set()), (2, {"1"})]
    assert ids == {1: (1,), 2: (2,)}
    assert selected[1] == [("A", 1, "M")]
    assert all(item.beam_ids == [90] and item.beam_id == 90 for item in tasks)


def test_same_type_number_change_does_not_change_duration_signature():
    signature = ScheduleService._beam_duration_signature
    assert signature([("A", 500, "M"), ("A", 200, "M")]) == signature([("A", None, None)])
    assert signature([("A", 500, "M"), ("B", 300, "M")]) != signature([("A", 400, "M"), ("B", 400, "M")])


def test_resource_deadlines_come_from_production_and_late_material_remains_a_risk():
    dye_start = datetime(2026, 8, 6, 2, tzinfo=timezone.utc)
    weave_start = dye_start + timedelta(days=2)
    material_ready = dye_start + timedelta(days=1)
    steps = [
        {"batch_id": 10, "task_id": 1, "operation_code": "OP-101", "start_at": dye_start,
         "end_at": dye_start + timedelta(days=1), "machine_code": "D1", "machine_type": "DYE",
         "machine_name": "", "machine_status": "AVAILABLE", "material_ready_at": material_ready},
        {"batch_id": 10, "task_id": 2, "operation_code": "OP-107", "start_at": weave_start,
         "end_at": weave_start + timedelta(days=1), "machine_code": "W1", "machine_type": "WEAVE",
         "machine_name": "", "machine_status": "STOPPED", "material_ready_at": material_ready},
    ]
    prepared = preparation_windows(steps, {"warping_lead_days": 1, "yarn_prep_lead_days": 2})
    deadlines = ScheduleService._resource_deadlines(steps, prepared, {"reed_threading_lead_hours": 4})
    by_resource = {(row["resource_type"], row.get("resource_code")): row["latest_ready_at"] for row in deadlines}
    assert by_resource == {
        ("YARN", None): (dye_start - timedelta(days=3)).isoformat(),
        ("BEAM", None): dye_start.isoformat(),
        ("COMB", None): (weave_start - timedelta(hours=4)).isoformat(),
        ("MACHINE", "D1"): dye_start.isoformat(),
        ("MACHINE", "W1"): weave_start.isoformat(),
    }
    risks = ScheduleService._schedule_resource_risks(steps, deadlines)
    assert {(risk["batch_id"], risk["label"]) for risk in risks} == {(10, "设备恢复假设"), (10, "物料预计晚到")}
