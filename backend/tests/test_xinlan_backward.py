import asyncio
from datetime import datetime, timedelta, timezone
from inspect import getsource
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

from app.plugin.module_xinlan.production_batch.service import _MERGE_SOURCE_SELECT
from app.plugin.module_xinlan.schedule import service as schedule_service
from app.plugin.module_xinlan.schedule.backward import due_end, latest_segments, place_backward, planning_calendar_range
from app.plugin.module_xinlan.schedule.dependency_validation import dependency_issues
from app.plugin.module_xinlan.schedule.schema import ScheduleInsertAnalysisSchema
from app.plugin.module_xinlan.schedule.service import ScheduleService

NOW = datetime(2026, 10, 30, tzinfo=timezone.utc)


def fixture(days=10):
    tasks = [NS(id=i, task_no=str(i), machine_id=i, sequence_no=i,
                process_operation_id=i, start_at=NOW+timedelta(hours=i),
                end_at=NOW+timedelta(hours=i+1)) for i in (1, 2)]
    batch = {1: dict(route_id=1, due_at=NOW+timedelta(days=days), material_ready_at=NOW)}
    operations = {i:NS(operation_id=i) for i in (1,2)}
    return tasks, batch, operations


def run(tasks, batch, operations, free=None):
    return place_backward(tasks, [(t,1,1000) for t in tasks], batch, operations, [], NOW,
        free or (lambda mid, peers: [(NOW,NOW+timedelta(days=30))]), lambda b,o:120)


def test_customer_date_moves_both_operations_and_keeps_handover():
    one,b,ops = fixture(10)
    two,c,ops = fixture(17)
    assert run(one,b,ops)[0]['strategy'] == 'BACKWARD'
    run(two,c,ops)
    assert two[-1].end_at-one[-1].end_at == timedelta(days=7)
    assert one[0].end_at+timedelta(hours=2) == one[1].start_at


def test_shift_gap_not_counted_as_processing():
    result = latest_segments([(NOW,NOW+timedelta(hours=1)),
        (NOW+timedelta(hours=8),NOW+timedelta(hours=9))], NOW, NOW+timedelta(days=1),7200)
    assert len(result) == 2
    assert sum((e-s).total_seconds() for s,e in result) == 7200


def test_component_failure_preserves_all_original_windows():
    tasks,b,ops = fixture()
    old = [(t.start_at,t.end_at) for t in tasks]
    result = run(tasks,b,ops,lambda mid, peers: [] if mid==1 else [(NOW,NOW+timedelta(days=30))])
    assert result[0]['strategy'] == 'FAILED'
    assert [(t.start_at,t.end_at) for t in tasks] == old


def test_shared_task_connects_members_and_preserves_processing_quantity():
    tasks,b,ops = fixture()
    b[2] = dict(b[1])
    extra = NS(id=3,task_no='3',machine_id=3,sequence_no=2,process_operation_id=2,
               start_at=NOW,end_at=NOW+timedelta(hours=2))
    tasks.append(extra)
    links = [(tasks[0],1,1000),(tasks[0],2,2000),(tasks[1],1,1000),(extra,2,2000)]
    result = place_backward(tasks,links,b,ops,[],NOW,
        lambda mid,peers:[(NOW,NOW+timedelta(days=30))],lambda b,o:120)
    assert len(result) == 1 and result[0]['batch_ids'] == [1,2]
    assert tasks[0].end_at+timedelta(hours=2) <= min(tasks[1].start_at,extra.start_at)
    assert extra.end_at-extra.start_at == timedelta(hours=2)


def test_shared_task_uses_earliest_or_latest_group_deadline_without_rewriting_member_dues():
    first_due, last_due = NOW+timedelta(days=10), NOW+timedelta(days=20)
    ends = {}
    for anchor, expected_due in [('earliest', first_due), ('latest', last_due)]:
        task = NS(id=9, task_no='shared', machine_id=9, sequence_no=1,
                  process_operation_id=1, start_at=NOW, end_at=NOW+timedelta(hours=1))
        batches = {
            1: dict(route_id=1, due_at=first_due, material_ready_at=NOW),
            2: dict(route_id=1, due_at=last_due, material_ready_at=NOW),
        }
        result = place_backward(
            [task], [(task, 1, 1000), (task, 2, 1000)], batches,
            {1: NS(operation_id=1)}, [], NOW,
            lambda mid, peers: [(NOW, NOW+timedelta(days=30))], lambda b, o: 0,
            effective_due_by_task={id(task): due_end(expected_due)},
        )
        assert result[0]['strategy'] == 'BACKWARD'
        assert task.end_at == due_end(expected_due)
        assert batches[1]['due_at'] == first_due
        assert batches[2]['due_at'] == last_due
        ends[anchor] = task.end_at
    assert ends['earliest'] != ends['latest']


def test_material_ready_and_missing_due_are_explicit():
    tasks,b,ops = fixture()
    b[1]['material_ready_at'] = NOW+timedelta(days=20)
    assert run(tasks,b,ops)[0]['strategy'] == 'FAILED'
    b[1]['due_at'] = None
    b[1]['customer_due_at'] = NOW + timedelta(days=14)
    assert '缺少承诺交期' in run(tasks,b,ops)[0]['reason']


def test_schedule_merge_readiness_and_insert_risk_use_planning_due_only():
    schedule_source = "\n".join((
        getsource(ScheduleService.generate_plan),
        getsource(ScheduleService._refresh_formal_candidate),
        getsource(ScheduleService.analyze_insert),
    ))
    merge_source = str(_MERGE_SOURCE_SELECT)

    assert "po.planning_due_date::timestamp AT TIME ZONE 'Asia/Shanghai' AS due_at" in schedule_source
    assert "po.planning_due_date::timestamp AT TIME ZONE 'Asia/Shanghai' AS promised_due_at" in schedule_source
    assert "so.promised_date" not in schedule_source
    assert "so.promised_at" not in schedule_source
    assert "po.planning_due_date AS promised_date" in merge_source
    assert "so.promised_date" not in merge_source


def test_insert_without_planning_due_returns_due_unset_and_unknown_ontime(monkeypatch):
    batch = dict(
        id=1, tenant_name="Test", batch_no="B-1", route_id=10, quantity=1000,
        material_ready_at=None, product_id=20, product_code="P-20",
        production_order_no="MO-1", sales_order_no="SO-1", customer_level="A",
        promised_due_at=None,
    )
    query_result = Mock()
    query_result.mappings.return_value.first.return_value = batch

    def scalar_result(rows):
        return NS(all=lambda: rows)

    operation = NS(id=1, operation_id=101, seq_no=1)
    operation_info = NS(id=101, operation_code="WEAVE", operation_name="织造")
    session = NS(
        execute=AsyncMock(return_value=query_result),
        scalars=AsyncMock(side_effect=[
            scalar_result([operation]), scalar_result([operation_info]),
            scalar_result([]), scalar_result([]), scalar_result([]),
            scalar_result([]), scalar_result([]), scalar_result([]), scalar_result([]),
        ]),
    )
    step = dict(
        operation_role="WEAVE", start_at=NOW, end_at=NOW + timedelta(hours=1),
        machine_code="M-1", machine_id=1,
    )
    monkeypatch.setattr(schedule_service, "get_json_param", AsyncMock(return_value={}))
    monkeypatch.setattr(ScheduleService, "_planning_objective_params", Mock(return_value={
        "capacity_basis": "test", "high_capacity": False,
    }))
    monkeypatch.setattr(ScheduleService, "_load_mapping_scope", AsyncMock(return_value={20: {20}}))
    monkeypatch.setattr(ScheduleService, "_load_production_rates", AsyncMock(return_value=None))
    monkeypatch.setattr(ScheduleService, "_simulate_insert_steps", Mock(return_value={
        "steps": [step], "insert_windows": [], "feasible": True,
        "final_end": step["end_at"], "option_pools": [],
    }))
    monkeypatch.setattr(ScheduleService, "_check_insert_resources", AsyncMock(return_value={
        "beam": None, "reed": None, "blocked": False, "turnover_buffer_minutes": 0,
        "warnings": [], "reasons": [],
    }))
    monkeypatch.setattr(ScheduleService, "_check_insert_yarn", AsyncMock(return_value={
        "items": [], "status": "OK", "blocked": False, "basis": None,
        "required_qty": 0, "available_qty": 0, "gap_qty": 0,
        "reasons": [], "warnings": [],
    }))
    monkeypatch.setattr(ScheduleService, "_simulate_pushback", Mock(return_value=[]))

    result = asyncio.run(ScheduleService.analyze_insert(
        session, "tenant-A", ScheduleInsertAnalysisSchema(
            batch_id=1, earliest_start=NOW, due_at=NOW - timedelta(days=1),
        ),
    ))

    assert result["due_at"] is None
    assert result["due_source"] == "MISSING"
    assert result["status"] == "DUE_UNSET"
    assert result["alternatives"][0]["on_time"] is None
    assert "订单未设置承诺交期" in result["message"]
    batch_sql = str(session.execute.call_args.args[0])
    assert "po.planning_due_date" in batch_sql
    assert "so.promised_date" not in batch_sql
    assert "so.promised_at" not in batch_sql


def test_shared_predecessor_cannot_move_past_unselected_member_weave():
    rows=[dict(batch_id=1,route_id=10,step_id=1,operation_id=1,seq_no=1,
               start_at=NOW,end_at=NOW+timedelta(hours=3),handover_minutes=0),
          dict(batch_id=1,route_id=10,step_id=2,operation_id=2,seq_no=2,
               start_at=NOW+timedelta(hours=2),end_at=NOW+timedelta(hours=4),handover_minutes=60)]
    assert dependency_issues(rows,[])
    rows[1]['start_at']=NOW+timedelta(hours=4)
    rows[1]['end_at']=NOW+timedelta(hours=5)
    assert not dependency_issues(rows,[])


def test_split_operation_waits_until_all_machine_parts_finish():
    rows=[dict(batch_id=1,route_id=10,step_id=1,operation_id=1,seq_no=1,
               start_at=NOW,end_at=NOW+timedelta(hours=1),handover_minutes=0),
          dict(batch_id=1,route_id=10,step_id=1,operation_id=1,seq_no=1,
               start_at=NOW,end_at=NOW+timedelta(hours=3),handover_minutes=0),
          dict(batch_id=1,route_id=10,step_id=2,operation_id=2,seq_no=2,
               start_at=NOW+timedelta(hours=2),end_at=NOW+timedelta(hours=4),handover_minutes=0)]
    assert dependency_issues(rows,[])


def test_expired_due_stays_backward_and_does_not_change_with_wall_clock():
    first, batches, ops = fixture(-20)
    second, _, _ = fixture(-20)
    free = lambda mid, peers: [(NOW-timedelta(days=365), NOW+timedelta(days=30))]
    for tasks, clock in [(first, NOW), (second, NOW+timedelta(days=100))]:
        result = place_backward(tasks, [(t,1,1000) for t in tasks], batches, ops,
            [], clock, free, lambda b,o:120, allow_past=True)
        assert result[0]['strategy'] == 'BACKWARD'
        assert result[0]['risks']
        assert tasks[-1].end_at == due_end(batches[1]['due_at'])
        assert tasks[-1].end_at < clock
        assert tasks[0].end_at + timedelta(hours=2) == tasks[1].start_at
    assert [(t.start_at,t.end_at) for t in first] == [(t.start_at,t.end_at) for t in second]
    assert planning_calendar_range(batches.values(), NOW) == planning_calendar_range(
        batches.values(), NOW+timedelta(days=100))


def test_past_allowed_does_not_fabricate_working_calendar_or_missing_due():
    tasks, batches, ops = fixture(-20)
    before = [(t.start_at,t.end_at) for t in tasks]
    result = place_backward(tasks,[(t,1,1) for t in tasks],batches,ops,[],NOW,
        lambda mid,peers:[],lambda b,o:0,allow_past=True)
    assert result[0]['strategy']=='FAILED'
    assert before==[(t.start_at,t.end_at) for t in tasks]
    batches[1]['due_at']=None
    result = place_backward(tasks,[(t,1,1) for t in tasks],batches,ops,[],NOW,
        lambda mid,peers:[(NOW-timedelta(days=365),NOW)],lambda b,o:0,allow_past=True)
    assert result[0]['strategy']=='FAILED'


def test_due_deadline_is_start_of_customer_day_in_shanghai():
    from datetime import date
    assert due_end(date(2026,11,27)) == datetime(2026,11,26,16,tzinfo=timezone.utc)
    assert due_end(datetime(2026,11,27,12,tzinfo=timezone.utc)) == datetime(2026,11,27,12,tzinfo=timezone.utc)


def test_explicit_deadline_time_is_preserved_with_or_without_timezone():
    assert due_end(datetime(2026,11,27,17,30)) == datetime(2026,11,27,9,30,tzinfo=timezone.utc)
    tasks,batches,ops=fixture()
    batches[1]['due_at']=datetime(2026,11,10,17,30,tzinfo=timezone(timedelta(hours=8)))
    assert run(tasks,batches,ops)[0]['strategy']=='BACKWARD'
    assert tasks[-1].end_at == datetime(2026,11,10,9,30,tzinfo=timezone.utc)
