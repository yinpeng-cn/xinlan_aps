from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS

from app.plugin.module_xinlan.schedule.backward import latest_segments, place_backward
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
    assert result[0]['strategy'] == 'FORWARD_FALLBACK'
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


def test_material_ready_and_missing_due_are_explicit():
    tasks,b,ops = fixture()
    b[1]['material_ready_at'] = NOW+timedelta(days=20)
    assert run(tasks,b,ops)[0]['strategy'] == 'FORWARD_FALLBACK'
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
