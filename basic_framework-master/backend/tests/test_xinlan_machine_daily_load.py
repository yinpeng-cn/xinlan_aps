from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.plugin.module_xinlan.schedule.service import ScheduleService


LOCAL = timezone(timedelta(hours=8))
START = datetime(2026, 10, 29, tzinfo=LOCAL)


def task(start, end, id=1):
    return SimpleNamespace(id=id, start_at=start, end_at=end)


def test_cross_midnight_task_is_split_into_fourteen_local_days():
    rows = ScheduleService._daily_machine_load(
        [task(START+timedelta(hours=23), START+timedelta(days=1,hours=2))], [], {1},
        START, START+timedelta(days=14))
    assert len(rows) == 14
    assert rows[0]['date'] == '2026-10-29'
    assert [day['planned_minutes'] for day in rows[:3]] == [60,120,0]
    assert sum(day['locked_minutes'] for day in rows) == 180
    assert sum(day['available_minutes'] for day in rows) == 14*1440


def test_overlapping_maintenance_is_deducted_once_and_open_end_is_respected():
    rows = ScheduleService._daily_machine_load([], [
        task(START, START+timedelta(hours=6)),
        task(START+timedelta(hours=4), START+timedelta(hours=8)),
        task(START+timedelta(days=1), None),
    ], set(), START, START+timedelta(days=2))
    assert rows[0]['available_minutes'] == 16*60
    assert rows[1]['available_minutes'] == 0
    assert rows[1]['load_percent'] == 0


def test_overload_is_not_capped_in_data_and_partial_day_is_clipped():
    rows = ScheduleService._daily_machine_load([
        task(START,START+timedelta(days=2)), task(START,START+timedelta(days=2),2),
    ], [], set(), START+timedelta(hours=12), START+timedelta(days=1,hours=6))
    assert [day['available_minutes'] for day in rows] == [720,360]
    assert [day['planned_minutes'] for day in rows] == [1440,720]
    assert all(day['load_percent'] == 200 for day in rows)
