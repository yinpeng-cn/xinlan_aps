from datetime import datetime,timedelta,timezone
from app.plugin.module_xinlan.schedule.logical_operations import logical_windows,logical_leads
from app.plugin.module_xinlan.schedule.dependency_validation import dependency_issues

NOW=datetime(2026,10,30,tzinfo=timezone.utc)

def inputs():
    batches=[dict(id=1,route_id=10,quantity=1000,material_ready_at=NOW)]
    ops=[dict(id=i,route_id=10,operation_id=i,operation_code=code,seq_no=i,
              min_transfer_minutes=10,standard_minutes=60)
         for i,code in enumerate(('OP-105','OP-101','OP-109','OP-110','OP-001'),1)]
    tasks=[dict(batch_id=1,route_id=10,step_id=i,operation_id=i,seq_no=i,
                start_at=NOW+timedelta(hours=start),end_at=NOW+timedelta(hours=start+2),handover_minutes=10)
           for i,start in ((2,3),(5,9))]
    return batches,ops,tasks

def test_full_logical_route_keeps_quantities_and_no_fake_device_or_feedback():
    b,o,t=inputs()
    logical,issues=logical_windows(b,o,t,lambda op,qty:op.standard_minutes)
    assert not issues
    assert {r['operation_code'] for r in logical}=={'OP-105','OP-109','OP-110'}
    assert not dependency_issues(t+logical,[])
    assert all(r['quantity']=='1000' and r['machine_id'] is None and r['execution_status'] is None for r in logical)

def test_manual_work_cannot_be_hidden_by_too_short_dye_weave_gap():
    b,o,t=inputs()
    t[-1]['start_at']=t[0]['end_at']+timedelta(minutes=30)
    t[-1]['end_at']=t[-1]['start_at']+timedelta(hours=2)
    logical,issues=logical_windows(b,o,t,lambda op,qty:op.standard_minutes)
    assert issues or dependency_issues(t+logical,[])

def test_material_readiness_and_missing_downstream_are_blockers():
    b,o,t=inputs()
    b[0]['material_ready_at']=t[0]['start_at']
    assert logical_windows(b,o,t,lambda op,qty:op.standard_minutes)[1]
    assert logical_windows(b,o,[],lambda op,qty:op.standard_minutes)[1]


def test_due_anchored_readiness_is_risk_but_physical_dependencies_stay_hard():
    b,o,t=inputs()
    b[0]['material_ready_at']=NOW+timedelta(days=20)
    logical,issues=logical_windows(b,o,t,lambda op,qty:op.standard_minutes,readiness_as_risk=True)
    assert not issues and any(r['readiness_risk'] for r in logical)
    assert not dependency_issues(t+logical,[])
    assert logical_windows(b,o,[],lambda op,qty:op.standard_minutes,readiness_as_risk=True)[1]
    t[-1]['start_at']=t[0]['end_at']+timedelta(minutes=30)
    logical,issues=logical_windows(b,o,t,lambda op,qty:op.standard_minutes,readiness_as_risk=True)
    assert issues or dependency_issues(t+logical,[])

def test_ball_warping_uses_the_same_fixed_non_machine_validation():
    b,o,t=inputs();o[0]['operation_code']='OP-106'
    logical,issues=logical_windows(b,o,t,lambda op,qty:op.standard_minutes)
    assert not issues and any(r['operation_code']=='OP-106' for r in logical)

def test_backward_lead_includes_all_manual_work_and_transfer():
    b,o,t=inputs()
    gaps=logical_leads(o,1000,lambda op,qty:op.standard_minutes)
    assert gaps[2]==80
    assert gaps[5]==150
    assert set(gaps)=={2,5}
