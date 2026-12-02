import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest

from app.plugin.module_xinlan.readiness.service import ReadinessService
from app.plugin.module_xinlan.schedule.production_rates import ProductionRates
from app.plugin.module_xinlan.schedule.service import ScheduleService


def _selection_fixture(monkeypatch, second_capacity=300):
    start = datetime(2026, 12, 2, tzinfo=timezone.utc)
    task = NS(
        id=7, task_no="WEAVE-7", machine_id=10, batch_id=1,
        process_operation_id=12, start_at=start,
        end_at=start + timedelta(minutes=1000),
        _calendar_segments=[(start, start + timedelta(minutes=1000))],
    )
    machine = NS(
        id=10, machine_code="028", machine_type="WEAVING",
        machine_name="织机 028", machine_model="Loom", workshop_id=31,
    )
    operation = NS(
        id=12, operation_id=12, seq_no=1, quantity_unit="M",
        setup_minutes=5, changeover_minutes=10,
    )
    batch = {"id": 1, "product_id": 7, "route_id": 3, "quantity": Decimal("800")}
    beams = [
        {"id": 1, "beam_code": "A-1", "beam_type": "A", "capacity": Decimal("500"), "capacity_unit": "M"},
        {"id": 2, "beam_code": "B-1", "beam_type": "B", "capacity": Decimal(str(second_capacity)), "capacity_unit": "M"},
    ]
    context = {"beams": beams, "selected": [], "held_reservations": []}

    monkeypatch.setattr(
        ReadinessService, "_load_resource_context", AsyncMock(return_value=context),
    )
    monkeypatch.setattr(
        ReadinessService, "_load_param_map",
        AsyncMock(return_value={1: {"beam_type": None}}),
    )
    monkeypatch.setattr(
        ScheduleService, "_beam_demand_from_history",
        AsyncMock(return_value={"status": "OK", "qty": 2}),
    )

    def choose(context, task_value, resource_type, preferred, need, **kwargs):
        selected_codes = {
            entry[1] for entry in context.get("selected", [])
            if len(entry) >= 2 and entry[0] == resource_type
        }
        candidates = [beam for beam in context["beams"] if beam["beam_code"] not in selected_codes]
        return [(beam["id"], beam["beam_code"]) for beam in candidates[:need]]

    monkeypatch.setattr(ReadinessService, "_choose_resources", staticmethod(choose))
    rates = ProductionRates(
        operation_labels={12: "织造"}, by_operation={12: {}},
        weaving_speeds={("二分厂", "A"): Decimal("500"), ("二分厂", "B"): Decimal("250")},
        weaving_densities={1: Decimal("20.32")},
        workshop_names={31: "织造二分厂"},
    )
    placements = []

    def replan():
        placements.append(task.end_at - task.start_at)
        return [{"strategy": "FORWARD"}]

    result = asyncio.run(ScheduleService._select_joint_weaving_resources(
        NS(), "tenant-1", [task], [(task, 1, Decimal("800"))], {1: batch},
        {12: operation}, {10: machine},
        lambda *_: [machine], lambda *_: {10: 1000}, lambda *_: [],
        replan, production_rates=rates,
    ))
    return task, placements, result


def test_trial_replans_with_actual_mixed_beam_types_and_capacities(monkeypatch):
    task, placements, result = _selection_fixture(monkeypatch)

    # 500m / .625m/min + 300m / .3125m/min + 15m preparation/changeover.
    assert task.end_at - task.start_at == timedelta(minutes=1775)
    assert placements == [timedelta(minutes=1775)]
    assert result["missing_after"] == 0
    assert result["warnings"] == []


def test_trial_reports_when_selected_mixed_beam_capacity_is_too_small(monkeypatch):
    task, placements, result = _selection_fixture(monkeypatch, second_capacity=200)

    assert task.end_at - task.start_at == timedelta(minutes=1000)
    # Candidate machine evaluation still runs its unchanged conservative window;
    # it is not reported feasible for an exact mixed-type duration.
    assert placements == [timedelta(minutes=1000)]
    assert result["missing_after"] == 1
    assert any("米容量不足" in warning for warning in result["warnings"])
