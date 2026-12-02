from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS

import pytest

from app.plugin.module_xinlan.schedule.backward import latest_segments, place_backward
from app.plugin.module_xinlan.schedule.forward import earliest_segments, place_forward
from app.plugin.module_xinlan.schedule.service import ScheduleService

NOW = datetime(2026, 11, 4, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def freeze_service_clock(monkeypatch):
    import app.plugin.module_xinlan.schedule.service as module

    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz) if tz else NOW.replace(tzinfo=None)

    monkeypatch.setattr(module, "datetime", FixedDateTime)


def fixture():
    tasks = [NS(id=i, task_no=str(i), machine_id=i, sequence_no=i,
        process_operation_id=i, start_at=NOW+timedelta(days=1), end_at=NOW+timedelta(days=1,hours=1),
        _calendar_segments=[(NOW,NOW+timedelta(hours=3 if i==1 else 4))]) for i in (1,2)]
    batches = {1:dict(id=1,route_id=1,due_at=NOW-timedelta(days=20),material_ready_at=NOW,
        earliest_by_step={1:NOW+timedelta(days=2)})}
    operations = {i:NS(operation_id=i,seq_no=i) for i in (1,2)}
    links = [(task,1,2000) for task in tasks]
    return tasks,batches,operations,links


def free(mid,peers):
    result=[(NOW,NOW+timedelta(days=10))]
    for task in peers:
        if task.machine_id!=mid:
            continue
        pieces=[]
        for start,end in result:
            if task.end_at<=start or task.start_at>=end:
                pieces.append((start,end))
            else:
                if start<task.start_at: pieces.append((start,task.start_at))
                if task.end_at<end: pieces.append((task.end_at,end))
        result=pieces
    return result


def test_past_due_forward_rebuilds_new_durations_and_preparation_bounds():
    tasks,batches,operations,links=fixture()
    assert place_backward(tasks,links,batches,operations,[],NOW,free,lambda b,o:720)[0]['strategy']=='FAILED'
    result=place_forward(tasks,links,batches,operations,[],NOW,free,lambda b,o:720,{1})
    assert result[0]['strategy']=='FORWARD' and result[0]['due_risk']
    assert tasks[0].start_at>=NOW+timedelta(days=2)
    assert tasks[0].end_at-tasks[0].start_at==timedelta(hours=3)
    assert tasks[1].end_at-tasks[1].start_at==timedelta(hours=4)
    assert tasks[1].start_at>=tasks[0].end_at+timedelta(minutes=720)


def test_forward_uses_working_segments_and_skips_calendar_gaps():
    parts=earliest_segments([(NOW,NOW+timedelta(hours=1)),
        (NOW+timedelta(hours=8),NOW+timedelta(hours=10))],NOW,7200)
    assert len(parts)==2 and sum((b-a).total_seconds() for a,b in parts)==7200


def test_shared_component_failure_preserves_every_original_window():
    tasks,batches,operations,links=fixture()
    batches[2]={**batches[1],'id':2}
    extra=NS(id=3,task_no='3',machine_id=3,sequence_no=2,process_operation_id=2,
        start_at=NOW,end_at=NOW+timedelta(hours=2))
    tasks.append(extra)
    links.extend([(tasks[0],2,1000),(extra,2,1000)])
    before=[(t.start_at,t.end_at,getattr(t,'_calendar_segments',None)) for t in tasks]
    result=place_forward(tasks,links,batches,operations,[],NOW,
        lambda mid,peers:[] if mid==3 else free(mid,peers),lambda b,o:720,{1})
    assert result[0]['strategy']=='FAILED' and result[0]['batch_ids']==[1,2]
    assert before==[(t.start_at,t.end_at,getattr(t,'_calendar_segments',None)) for t in tasks]


def test_forward_shared_members_keep_strictest_material_bound_and_no_device_overlap():
    tasks,batches,operations,links=fixture()
    batches[2]={**batches[1],'id':2,'earliest_by_operation':{1:NOW+timedelta(days=5)}}
    links.append((tasks[0],2,1000))
    tasks[1].machine_id=tasks[0].machine_id
    assert place_forward(tasks,links,batches,operations,[],NOW,free,lambda b,o:0,{1})[0]['strategy']=='FORWARD'
    assert tasks[0].start_at>=NOW+timedelta(days=5)
    assert tasks[1].start_at>=tasks[0].end_at


@pytest.mark.parametrize('kind',['FS','SS','FF','SF'])
def test_forward_preserves_explicit_dependency_types(kind):
    tasks,batches,operations,links=fixture()
    relation=NS(route_id=1,predecessor_operation_id=1,successor_operation_id=2,
        precedence_type=kind,min_lag_minutes=600)
    result=place_forward(tasks,links,batches,operations,[relation],NOW,free,lambda b,o:0,{1})
    assert result[0]['strategy']=='FORWARD'
    bound=(tasks[0].end_at if kind in {'FS','FF'} else tasks[0].start_at)+timedelta(minutes=600)
    assert (tasks[1].start_at if kind in {'FS','SS'} else tasks[1].end_at)>=bound


def test_cycle_remains_hard_failure():
    tasks,batches,operations,links=fixture()
    relation=NS(route_id=1,predecessor_operation_id=2,successor_operation_id=1,
        precedence_type='FS',min_lag_minutes=0)
    assert place_forward(tasks,links,batches,operations,[relation],NOW,free,lambda b,o:0,{1})[0]['strategy']=='FAILED'


def test_formal_refresh_guard_does_not_touch_locked_or_manually_adjusted_tasks():
    import asyncio
    class NoDatabase:
        def __getattr__(self,name): raise AssertionError('guard must return before reading or writing')
    for lock,status,version in [('LOCKED','PLANNED',1),('UNLOCKED','SCHEDULED',1),('UNLOCKED','PLANNED',2)]:
        task=NS(lock_state=lock,status=status,version=version)
        asyncio.run(ScheduleService._refresh_formal_candidate(NoDatabase(),'1',NS(),[task]))


@pytest.mark.parametrize('has_calendar',[True,False])
def test_real_formal_refresh_rebuilds_or_restores_without_accepting_stale_envelope(monkeypatch,has_calendar):
    import asyncio
    from unittest.mock import AsyncMock
    from app.core.exceptions import CustomException
    import app.plugin.module_xinlan.schedule.service as module
    tasks,batches,operations,links=fixture()
    for task in tasks:
        task.batch_id=1;task.lock_state='UNLOCKED';task.status='PLANNED';task.version=1;task.warning_text='original'
    batch={**batches[1], 'product_id':3,'quantity':2000}
    for key,op in operations.items():
        op.id=key;op.route_id=1;op.min_transfer_minutes=0
    route=[dict(id=key,route_id=1,operation_id=key,operation_code='OP-101' if key==1 else 'OP-001',
        seq_no=key,min_transfer_minutes=0) for key in operations]
    persistent=[NS(task_id=t.id,start_at=t.start_at,end_at=t.end_at) for t in tasks]
    old=[(t.start_at,t.end_at) for t in tasks]
    class Result:
        def __init__(self,value):self.value=value
        def scalars(self):return self
        def mappings(self):return self
        def all(self):return self.value
        def scalar_one(self):return self.value[0]
    class Session:
        def __init__(self):
            self.reads=iter([[NS(task_id=t.id,batch_id=1,quantity=2000) for t in tasks],[batch],route])
            self.scalar_reads=iter([[NS(id=i,machine_type='DYEING') for i in (1,2)],[],[],[],[],
                list(operations.values()),[],persistent,[]])
            self.deleted=0;self.added=[];self.flushed=0
        async def execute(self,statement,params=None):
            if str(statement).startswith('DELETE'):
                self.deleted+=1;return Result([])
            if 'information_schema.columns' in str(statement):
                return Result([False])
            if 'SELECT members.task_id, card.warp_color' in str(statement):
                return Result([(t.id, 'BLUE') for t in tasks])
            return Result(next(self.reads, []))
        async def scalars(self,statement):return Result(next(self.scalar_reads))
        def add(self,value):self.added.append(value)
        async def flush(self):self.flushed+=1
    monkeypatch.setattr(module,'get_json_param',AsyncMock(return_value={
        'schedule':{'yarn_prep_lead_days':1,'warping_lead_days':1},
        # 本用例专门验证贴交期倒排这条口径，锚点必须显式钉住 due（默认已是 asap）。
        'policy':{'general':{'placementAnchor':'due'}}}))
    monkeypatch.setattr(ScheduleService,'_preparation_context',AsyncMock())
    monkeypatch.setattr(ScheduleService,'_load_preparation_minutes',AsyncMock(return_value={}))
    monkeypatch.setattr(ScheduleService,'_calendar_availability',lambda *a: {i:[(NOW-timedelta(days=365),NOW+timedelta(days=10))] if has_calendar else [] for i in (1,2)})
    monkeypatch.setattr(ScheduleService,'_resource_blockers',lambda *a: [])
    monkeypatch.setattr(ScheduleService,'_machine_minutes',lambda op,*a,**kw:180 if op.id==1 else 240)
    plan=NS(id=7, summary={'keep':42})
    session=Session()
    if not has_calendar:
        with pytest.raises(CustomException,match='顺排均失败'):
            asyncio.run(ScheduleService._refresh_formal_candidate(session,'1',plan,tasks))
        assert [(t.start_at,t.end_at) for t in tasks]==old
        assert all(t._calendar_segments==[(s.start_at,s.end_at)] for t,s in zip(tasks,persistent))
        assert not session.deleted and not session.added and not session.flushed
        assert plan.summary=={'keep':42}
    else:
        asyncio.run(ScheduleService._refresh_formal_candidate(session,'1',plan,tasks))
        assert plan.summary['formal_placement'][0]['strategy']=='FORWARD'
        assert plan.summary['formal_placement'][0]['due_risk']
        assert session.deleted==1 and session.flushed==1
        assert sum(s.processing_minutes for s in session.added)==420
        assert all(t.start_at >= NOW for t in tasks)
        assert all('交期风险' in t.warning_text for t in tasks)


def test_formal_refresh_falls_back_to_forward_with_due_risk(monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock
    import app.plugin.module_xinlan.schedule.service as module
    tasks,batches,operations,links=fixture()
    for task in tasks:
        task.batch_id=1;task.lock_state='UNLOCKED';task.status='PLANNED';task.version=1;task.warning_text=None
    # 交期 5 天前：唯一的交期前空档只有 1 小时，装不下 180/240 分钟 → 倒排必失败；
    # 当前时间之后有充足班次 → 顺排应成功并标注交期风险。
    batch={**batches[1], 'due_at':NOW-timedelta(days=5), 'product_id':3, 'quantity':2000}
    for key,op in operations.items():
        op.id=key;op.route_id=1;op.min_transfer_minutes=0
    route=[dict(id=key,route_id=1,operation_id=key,operation_code='OP-101' if key==1 else 'OP-001',
        seq_no=key,min_transfer_minutes=0) for key in operations]
    persistent=[NS(task_id=t.id,start_at=t.start_at,end_at=t.end_at) for t in tasks]
    class Result:
        def __init__(self,value):self.value=value
        def scalars(self):return self
        def mappings(self):return self
        def all(self):return self.value
        def scalar_one(self):return self.value[0]
    class Session:
        def __init__(self):
            self.reads=iter([[NS(task_id=t.id,batch_id=1,quantity=2000) for t in tasks],[batch],route])
            self.scalar_reads=iter([[NS(id=i,machine_type='DYEING') for i in (1,2)],[],[],[],[],
                list(operations.values()),[],persistent,[]])
            self.deleted=0;self.added=[];self.flushed=0
        async def execute(self,statement,params=None):
            if str(statement).startswith('DELETE'):
                self.deleted+=1;return Result([])
            if 'information_schema.columns' in str(statement):
                return Result([False])
            if 'SELECT members.task_id, card.warp_color' in str(statement):
                return Result([(t.id, 'BLUE') for t in tasks])
            return Result(next(self.reads, []))
        async def scalars(self,statement):return Result(next(self.scalar_reads))
        def add(self,value):self.added.append(value)
        async def flush(self):self.flushed+=1
    monkeypatch.setattr(module,'get_json_param',AsyncMock(return_value={'schedule':{'yarn_prep_lead_days':1,'warping_lead_days':1}}))
    monkeypatch.setattr(ScheduleService,'_preparation_context',AsyncMock())
    monkeypatch.setattr(ScheduleService,'_load_preparation_minutes',AsyncMock(return_value={}))
    monkeypatch.setattr(ScheduleService,'_calendar_availability',lambda *a: {i:[
        (NOW-timedelta(days=10),NOW-timedelta(days=10)+timedelta(hours=1)),
        (NOW,NOW+timedelta(days=10))] for i in (1,2)})
    monkeypatch.setattr(ScheduleService,'_resource_blockers',lambda *a: [])
    monkeypatch.setattr(ScheduleService,'_machine_minutes',lambda op,*a,**kw:180 if op.id==1 else 240)
    plan=NS(id=7, summary={'keep':42})
    session=Session()
    asyncio.run(ScheduleService._refresh_formal_candidate(session,'1',plan,tasks))
    placement=plan.summary['formal_placement']
    assert [r['strategy'] for r in placement]==['FORWARD'] and placement[0]['due_risk']
    assert all(t.start_at>=NOW for t in tasks)
    assert all('交期风险' in t.warning_text for t in tasks)
    assert session.deleted==1 and sum(s.processing_minutes for s in session.added)==420


def test_formal_refresh_asap_anchor_never_plans_in_the_past(monkeypatch):
    """默认锚点已改为尽早开工：交期已过也不能把计划写进过去的时间。"""
    import asyncio
    from unittest.mock import AsyncMock
    import app.plugin.module_xinlan.schedule.service as module
    tasks,batches,operations,links=fixture()
    for task in tasks:
        task.batch_id=1;task.lock_state='UNLOCKED';task.status='PLANNED';task.version=1;task.warning_text='original'
    # 交期 20 天前、齐套时间就是现在：倒排会把整条链路压到过去，尽早开工必须从 NOW 起。
    batch={**batches[1],'product_id':3,'quantity':2000}
    for key,op in operations.items():
        op.id=key;op.route_id=1;op.min_transfer_minutes=0
    route=[dict(id=key,route_id=1,operation_id=key,operation_code='OP-101' if key==1 else 'OP-001',
        seq_no=key,min_transfer_minutes=0) for key in operations]
    persistent=[NS(task_id=t.id,start_at=t.start_at,end_at=t.end_at) for t in tasks]
    class Result:
        def __init__(self,value):self.value=value
        def scalars(self):return self
        def mappings(self):return self
        def all(self):return self.value
        def scalar_one(self):return self.value[0]
    class Session:
        def __init__(self):
            self.reads=iter([[NS(task_id=t.id,batch_id=1,quantity=2000) for t in tasks],[batch],route])
            self.scalar_reads=iter([[NS(id=i,machine_type='DYEING') for i in (1,2)],[],[],[],[],
                list(operations.values()),[],persistent,[]])
            self.deleted=0;self.added=[];self.flushed=0
        async def execute(self,statement,params=None):
            if str(statement).startswith('DELETE'):
                self.deleted+=1;return Result([])
            if 'information_schema.columns' in str(statement):
                return Result([False])
            if 'SELECT members.task_id, card.warp_color' in str(statement):
                return Result([(t.id, 'BLUE') for t in tasks])
            return Result(next(self.reads, []))
        async def scalars(self,statement):return Result(next(self.scalar_reads))
        def add(self,value):self.added.append(value)
        async def flush(self):self.flushed+=1
    # 不给 placementAnchor → 走默认 asap
    monkeypatch.setattr(module,'get_json_param',AsyncMock(return_value={
        'schedule':{'yarn_prep_lead_days':1,'warping_lead_days':1}}))
    monkeypatch.setattr(ScheduleService,'_preparation_context',AsyncMock())
    monkeypatch.setattr(ScheduleService,'_load_preparation_minutes',AsyncMock(return_value={}))
    monkeypatch.setattr(ScheduleService,'_calendar_availability',lambda *a:{i:[
        (NOW-timedelta(days=30),NOW+timedelta(days=10))] for i in (1,2)})
    monkeypatch.setattr(ScheduleService,'_resource_blockers',lambda *a:[])
    monkeypatch.setattr(ScheduleService,'_machine_minutes',lambda op,*a,**kw:180 if op.id==1 else 240)
    plan=NS(id=7, summary={'keep':42})
    asyncio.run(ScheduleService._refresh_formal_candidate(Session(),'1',plan,tasks))
    assert plan.summary['placement_anchor']=='asap'
    assert [r['strategy'] for r in plan.summary['formal_placement']]==['FORWARD']
    assert all(t.start_at>=NOW for t in tasks)
    assert all(t.end_at>=NOW for t in tasks)
    assert all('交期风险' in t.warning_text for t in tasks)


def test_forward_seed_key_gives_the_earliest_due_the_early_slot():
    """同一台机只够抢一个早班时，排序键决定谁先排：交期最早的必须先排。

    顺排会把同设备上"还没重排的旧窗口"当成遮挡，所以两个任务的初始窗口都放到
    日历视界之外，这里只检验排序键本身。
    """
    stale = NOW + timedelta(days=60)
    loose = NS(id=1, task_no='1', machine_id=1, sequence_no=1, process_operation_id=1,
        start_at=stale, end_at=stale + timedelta(hours=3),
        _calendar_segments=[(stale, stale + timedelta(hours=3))])
    urgent = NS(id=2, task_no='2', machine_id=1, sequence_no=1, process_operation_id=1,
        start_at=stale, end_at=stale + timedelta(hours=3),
        _calendar_segments=[(stale, stale + timedelta(hours=3))])
    tasks = [loose, urgent]
    batch_by_id = {1: dict(id=1, due_at=NOW + timedelta(days=30), material_ready_at=NOW),
                   2: dict(id=2, due_at=NOW + timedelta(days=2), material_ready_at=NOW)}
    operations = {1: NS(operation_id=1, seq_no=1)}
    links = [(loose, 1, 1000), (urgent, 2, 1000)]

    def by_due(task):
        return (batch_by_id[2 if task is urgent else 1]['due_at'], task.sequence_no, task.task_no)

    # 不传排序键：按任务号，交期宽松的那单先抢早班。
    place_forward(tasks, links, batch_by_id, operations, [], NOW, free, lambda b, o: 0, set(batch_by_id))
    assert loose.start_at == NOW and urgent.start_at > loose.start_at
    for task in tasks:
        task.start_at = stale
        task.end_at = stale + timedelta(hours=3)
        task._calendar_segments = [(stale, stale + timedelta(hours=3))]
    # 传交期排序键：只剩 2 天交期的那单抢到早班。
    place_forward(tasks, links, batch_by_id, operations, [], NOW, free, lambda b, o: 0, set(batch_by_id),
                  seed_key=by_due)
    assert urgent.start_at == NOW and loose.start_at > urgent.start_at


WORK5 = [(NOW + timedelta(days=k, hours=8), NOW + timedelta(days=k, hours=16)) for k in range(5)]


def spans(excluded):
    """5 天白班日历，excluded 那几天已被别的活占用。"""
    return [window for index, window in enumerate(WORK5) if index not in excluded]


def test_forward_starts_at_the_earliest_slot_the_job_can_finish_in():
    # 第 2 天排着别的活：8 小时的早班块装不下 12 小时的任务，就不能只排一半再跳周。
    jumped = earliest_segments(spans({1}), NOW, 12 * 3600, working=WORK5)
    assert jumped == [(WORK5[2][0], WORK5[2][1]), (WORK5[3][0], WORK5[3][0] + timedelta(hours=4))]
    strided = earliest_segments(spans({1}), NOW, 12 * 3600)
    assert strided == [(WORK5[0][0], WORK5[0][1]), (WORK5[2][0], WORK5[2][0] + timedelta(hours=4))]


def test_backward_ends_in_the_latest_slot_the_job_can_finish_in():
    anchored = latest_segments(spans({3}), NOW, NOW + timedelta(days=5), 12 * 3600, working=WORK5)
    assert anchored == [(WORK5[1][0] + timedelta(hours=4), WORK5[1][1]), (WORK5[2][0], WORK5[2][1])]
    strided = latest_segments(spans({3}), NOW, NOW + timedelta(days=5), 12 * 3600)
    assert strided == [(WORK5[2][0] + timedelta(hours=4), WORK5[2][1]), (WORK5[4][0], WORK5[4][1])]


def test_place_forward_threads_calendar_blocks_into_the_search():
    task = NS(id=1, task_no='1', machine_id=1, sequence_no=1, process_operation_id=1,
        start_at=NOW, end_at=NOW + timedelta(hours=12),
        _calendar_segments=[(NOW, NOW + timedelta(hours=12))])
    result = place_forward([task], [(task, 1, 1000)], {1: dict(id=1, route_id=1,
        due_at=NOW + timedelta(days=30), material_ready_at=NOW)}, {1: NS(operation_id=1, seq_no=1)},
        [], NOW, lambda mid, peers: spans({1}), lambda b, o: 0, {1}, working=lambda mid: WORK5)
    assert result[0]['strategy'] == 'FORWARD' and not result[0]['due_risk']
    assert task.start_at == WORK5[2][0] and len(task._calendar_segments) == 2
