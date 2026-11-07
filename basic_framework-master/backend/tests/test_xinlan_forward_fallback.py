from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS

import pytest

from app.plugin.module_xinlan.schedule.backward import place_backward
from app.plugin.module_xinlan.schedule.forward import earliest_segments, place_forward
from app.plugin.module_xinlan.schedule.service import ScheduleService

NOW = datetime(2026, 11, 4, tzinfo=timezone.utc)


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
    class Session:
        def __init__(self):
            self.reads=iter([[NS(task_id=t.id,batch_id=1,quantity=2000) for t in tasks],[batch],route])
            self.scalar_reads=iter([[NS(id=i,machine_type='DYEING') for i in (1,2)],[],[],[],[],
                list(operations.values()),[],persistent,[]])
            self.deleted=0;self.added=[];self.flushed=0
        async def execute(self,statement,params=None):
            if str(statement).startswith('DELETE'):
                self.deleted+=1;return Result([])
            return Result(next(self.reads))
        async def scalars(self,statement):return Result(next(self.scalar_reads))
        def add(self,value):self.added.append(value)
        async def flush(self):self.flushed+=1
    monkeypatch.setattr(module,'get_json_param',AsyncMock(return_value={'schedule':{'yarn_prep_lead_days':1,'warping_lead_days':1}}))
    monkeypatch.setattr(ScheduleService,'_preparation_context',AsyncMock())
    monkeypatch.setattr(ScheduleService,'_load_preparation_minutes',AsyncMock(return_value={}))
    monkeypatch.setattr(ScheduleService,'_calendar_availability',lambda *a: {i:[(NOW-timedelta(days=365),NOW+timedelta(days=10))] if has_calendar else [] for i in (1,2)})
    monkeypatch.setattr(ScheduleService,'_resource_blockers',lambda *a: [])
    monkeypatch.setattr(ScheduleService,'_machine_minutes',lambda op,*a:180 if op.id==1 else 240)
    plan=NS(summary={'keep':42})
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
        assert plan.summary['formal_backward_placement'][0]['strategy']=='BACKWARD'
        assert session.deleted==1 and session.flushed==1
        assert sum(s.processing_minutes for s in session.added)==420
        assert all(t.end_at < NOW for t in tasks)
        assert all('按交期倒排' in t.warning_text for t in tasks)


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
    class Session:
        def __init__(self):
            self.reads=iter([[NS(task_id=t.id,batch_id=1,quantity=2000) for t in tasks],[batch],route])
            self.scalar_reads=iter([[NS(id=i,machine_type='DYEING') for i in (1,2)],[],[],[],[],
                list(operations.values()),[],persistent,[]])
            self.deleted=0;self.added=[];self.flushed=0
        async def execute(self,statement,params=None):
            if str(statement).startswith('DELETE'):
                self.deleted+=1;return Result([])
            return Result(next(self.reads))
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
    monkeypatch.setattr(ScheduleService,'_machine_minutes',lambda op,*a:180 if op.id==1 else 240)
    plan=NS(summary={'keep':42})
    session=Session()
    asyncio.run(ScheduleService._refresh_formal_candidate(session,'1',plan,tasks))
    placement=plan.summary['formal_backward_placement']
    assert [r['strategy'] for r in placement]==['FORWARD'] and placement[0]['due_risk']
    assert all(t.start_at>=NOW for t in tasks)
    assert all('交期风险' in t.warning_text for t in tasks)
    assert session.deleted==1 and sum(s.processing_minutes for s in session.added)==420
