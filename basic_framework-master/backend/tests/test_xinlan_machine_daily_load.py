from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
import asyncio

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


def test_type_prefers_model_then_workshop_process():
    machine = SimpleNamespace(machine_model='GA747', machine_type='WEAVING')
    workshop = SimpleNamespace(workshop_name='片染一车间')
    assert ScheduleService._machine_display_type(machine, workshop) == 'GA747'
    machine.machine_model = ' '
    assert ScheduleService._machine_display_type(machine, workshop) == '片染'
    assert ScheduleService._machine_display_type(machine, None) == '织造'


def test_availability_is_current_gap_not_window_origin_or_last_task_end():
    current = START + timedelta(hours=12)
    end = START + timedelta(days=14)
    assert ScheduleService._first_machine_gap([(START, START+timedelta(hours=10))], current, end) == current
    # Occupied now and overlapping maintenance/reservation must be merged.
    intervals = [(START, current+timedelta(hours=2)),
                 (current+timedelta(hours=1), current+timedelta(hours=3)),
                 (current+timedelta(hours=5), current+timedelta(hours=6))]
    assert ScheduleService._first_machine_gap(intervals, current, end) == current+timedelta(hours=3)
    assert ScheduleService._first_machine_gap([(START, end)], current, end) is None
    assert ScheduleService._first_machine_gap([], end, end) is None


def test_load_uses_reservations_and_faults_with_registry_status(monkeypatch):
    now = datetime.now(timezone.utc)
    start, end = now-timedelta(hours=1), now+timedelta(days=2)
    machines = [SimpleNamespace(id=i, machine_code=f'P{i}', machine_name=f'P{i}',
        machine_type='DYEING', machine_model=None, status='AVAILABLE', updated_time=now)
        for i in (1, 2)]
    workshop = SimpleNamespace(workshop_name='片染一车间')
    reservation = SimpleNamespace(resource_code='P1', task_id=None,
        reserved_from=start, reserved_to=now+timedelta(hours=2))
    fault = SimpleNamespace(machine_id=2, fault_at=start, actual_recover_at=None)
    session = SimpleNamespace(
        execute=AsyncMock(return_value=Mock(all=lambda: [(m, workshop) for m in machines])),
        scalars=AsyncMock(side_effect=[Mock(all=lambda: []), Mock(all=lambda: [reservation]),
                                      Mock(all=lambda: []), Mock(all=lambda: [fault])]))
    monkeypatch.setattr('app.plugin.module_xinlan.schedule.service.load_execution', AsyncMock(return_value=(
        {m.id: dict(state='IDLE', reason='最近执行已结束', observed_at=now, source='MES', evidence=[], expected_release_at=None) for m in machines}, [])))
    rows = asyncio.run(ScheduleService.get_machine_load(session, 'test', start, end))
    assert rows[0]['earliest_available_at'] == reservation.reserved_to
    assert rows[0]['status_text'] == '运行'
    assert 'CONFIRMED' in str(session.scalars.call_args_list[0].args[0].compile(compile_kwargs={'literal_binds': True}))
    assert rows[1]['earliest_available_at'] is None
    assert rows[1]['status_basis'] == '故障记录'
    assert rows[1]['risk_level'] == 'STOPPED'
    assert rows[1]['available_minutes'] == 0


def test_segment_gaps_and_unknown_execution_are_respected(monkeypatch):
    now = datetime.now(timezone.utc)
    start, end = now-timedelta(hours=1), now+timedelta(days=1)
    machine = SimpleNamespace(id=1, machine_code='P1', machine_name='P1', machine_type='DYEING',
        machine_model=None, status='AVAILABLE', updated_time=now)
    t = SimpleNamespace(id=10, machine_id=1, plan_id=1, lock_state='LOCKED', start_at=start, end_at=end)
    segment = SimpleNamespace(task_id=10, machine_id=1, start_at=start, end_at=start+timedelta(minutes=30))
    def session():
        return SimpleNamespace(execute=AsyncMock(return_value=Mock(all=lambda: [(machine,None)])),
            scalars=AsyncMock(side_effect=[Mock(all=lambda:[t]),Mock(all=lambda:[segment]),
                Mock(all=lambda:[]),Mock(all=lambda:[]),Mock(all=lambda:[])]))
    def evidence(state):
        return ({1:dict(state=state, reason='test execution', observed_at=now, source='MES', evidence=[], expected_release_at=None)},[])
    loader=AsyncMock(return_value=evidence('IDLE'))
    monkeypatch.setattr('app.plugin.module_xinlan.schedule.service.load_execution',loader)
    result=asyncio.run(ScheduleService.get_machine_load(session(),'test',start,end))[0]
    assert result['planned_minutes']==30
    assert result['locked_minutes']==30
    assert result['available_now']
    # A filtered plan view must not remove other formal plans from availability.
    segment.start_at,segment.end_at=now-timedelta(minutes=30),now+timedelta(hours=1)
    result=asyncio.run(ScheduleService.get_machine_load(session(),'test',start,end,plan_id=2))[0]
    assert result['planned_minutes']==0
    assert result['earliest_available_at']==segment.end_at
    loader.return_value=evidence('UNKNOWN')
    result=asyncio.run(ScheduleService.get_machine_load(session(),'test',start,end))[0]
    assert result['earliest_available_at']==segment.end_at
    assert result['risk_level']=='NORMAL'
    assert result['judgment_text']=='可承接'
    assert result['status_text']=='运行'

    loader.return_value=evidence('RUNNING')
    result=asyncio.run(ScheduleService.get_machine_load(session(),'test',start,end))[0]
    assert result['earliest_available_at']==segment.end_at
    assert result['risk_level']=='NORMAL'
    assert result['judgment_text']=='可承接'
    assert result['status_text']=='运行'
    assert result['availability_kind']=='PLAN'
    assert '不保证实际已释放' in result['availability_basis']
