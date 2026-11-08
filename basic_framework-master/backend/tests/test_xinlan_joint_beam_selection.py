from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS

from app.plugin.module_xinlan.schedule.joint_beam_selection import select_joint_machines


def task(number, machine=1):
    start = datetime(2026, 11, 27, tzinfo=timezone.utc)
    return NS(task_no=str(number), machine_id=machine, start_at=start,
              end_at=start+timedelta(hours=1), _calendar_segments=[(start,start+timedelta(hours=1))])


def test_selects_machine_with_beams_before_device_preference():
    t = task(1)
    def score():
        shortage = int(t.machine_id != 2)
        return shortage,shortage,{id(t):dict(shortage=shortage)}
    result = select_joint_machines([t],{id(t):[(1,60,0),(2,90,1440)]},
                                  lambda:[dict(strategy='BACKWARD')],score)
    assert t.machine_id == 2
    assert result['missing_before']==1 and result['missing_after']==0
    assert len(result['changes'])==1


def test_rejects_calendar_failure_and_restores_whole_shared_component():
    t, shared = task(1),task(2,3)
    original = shared.start_at
    def replan():
        shared.start_at += timedelta(days=1)
        return [dict(strategy='FAILED')]
    def score():
        return 1,1,{id(t):dict(shortage=1)}
    result=select_joint_machines([t,shared],{id(t):[(2,60,0)]},replan,score)
    assert t.machine_id==1 and shared.start_at==original
    assert result['changes']==[]


def test_fixed_machine_is_not_expanded_and_global_shortage_must_improve():
    a,b=task(1),task(2,2)
    def score():
        # Moving a onto b's machine would merely steal b's sole beam.
        checks={id(a):dict(shortage=int(a.machine_id==1)),id(b):dict(shortage=int(a.machine_id==2))}
        return 1,1,checks
    result=select_joint_machines([a,b],{id(a):[(1,60,0),(2,60,0)],id(b):[(2,60,0)]},
                                lambda:[dict(strategy='BACKWARD')],score)
    assert a.machine_id==1 and b.machine_id==2 and result['changes']==[]
