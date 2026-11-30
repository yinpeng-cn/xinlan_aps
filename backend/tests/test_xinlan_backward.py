from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS

from app.plugin.module_xinlan.schedule.backward import due_end, latest_segments, place_backward, planning_calendar_range
from app.plugin.module_xinlan.schedule.dependency_validation import dependency_issues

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
    assert '缺少客户交期' in run(tasks,b,ops)[0]['reason']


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
