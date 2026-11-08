"""审计快照必须可写入 JSON，并保持高精度数值及日期可还原。"""
import json
from datetime import date, datetime, time, timezone
from decimal import Decimal

from app.plugin.module_xinlan.schedule.service import ScheduleService


def test_task_audit_nested_values_round_trip(monkeypatch):
    instant = datetime(2026, 10, 29, 8, 30, tzinfo=timezone.utc)
    amount = Decimal("123456789012345678.123456789")
    original = {
        "quantity": amount,
        "nested": [{"at": instant, "day": date(2026, 10, 29),
                    "time": time(8, 30), "quantity": Decimal("0.0100")}],
        "ids": [1, 2], "enabled": True, "optional": None,
    }
    monkeypatch.setattr(ScheduleService, "_task_out", staticmethod(lambda _: original))
    encoded = ScheduleService._task_audit_value(object())
    stored = json.loads(json.dumps(encoded, allow_nan=False))
    assert stored == encoded
    assert stored["quantity"] == str(amount)
    assert Decimal(stored["quantity"]) == amount
    assert datetime.fromisoformat(stored["nested"][0]["at"]) == instant
    assert stored["nested"][0]["day"] == "2026-10-29"
    assert stored["nested"][0]["time"] == "08:30:00"
    assert stored["nested"][0]["quantity"] == "0.0100"
    assert original["quantity"] is amount
    assert original["nested"][0]["at"] is instant
    assert stored["ids"] == [1, 2]
    assert stored["enabled"] is True and stored["optional"] is None
