from datetime import datetime, timedelta, timezone
from decimal import Decimal
import pytest
from pydantic import ValidationError
from app.plugin.module_xinlan.resource.beam_history import summarize_history, beam_demand_quantity
from app.plugin.module_xinlan.resource.beam_lifecycle import beam_release_result, validate_transition
from app.plugin.module_xinlan.resource.schema import BeamHistoryImportRow, BeamLifecycleEvent, BeamCreate
from app.plugin.module_xinlan.resource.service import pick_beam_meters, beam_available_in_window

T=datetime.now(timezone.utc)+timedelta(days=10)

def history(meters,qty=1,**kw):
    return dict(id=int(meters),product_category="P",product_code="MODEL-A",yarn_spec="Cotton  32S",dye_meters=meters,empty_beam_qty=qty,**kw)

def test_per_batch_arithmetic_mean_not_median_or_weighted_ratio():
    stats=summarize_history([history(1000),history(2000),history(5000)],"P","COTTON32S")
    assert Decimal(stats['meters_decimal'])==Decimal(8000)/3
    assert stats['sample_count']==3
    assert beam_demand_quantity(5000,stats)==2
    stats=summarize_history([history(1000),history(6000,3)],"P","COTTON32S")
    assert stats['meters_decimal']=='1500'
    assert beam_demand_quantity(3000,stats)==2

def test_exact_keys_required_and_no_fallback():
    stats=summarize_history([history(1000)],"P","Cotton32S")
    baseline={'groups':[stats], 'plant':{'meters':6500},'types':[{'beam_type':'X','meters':6500}]}
    assert pick_beam_meters(baseline,'X',None)['reason']=='NO_MATCH_KEY'
    assert pick_beam_meters(baseline,product_category='Q',yarn_spec='Cotton32S')['meters'] is None
    assert pick_beam_meters(baseline,product_category='P',yarn_spec='Cotton40S')['meters'] is None
    assert pick_beam_meters(baseline,product_category='p',yarn_spec='ＣＯＴＴＯＮ３２Ｓ')['meters']==1000

@pytest.mark.parametrize('meters,qty',[(0,1),(-1,1),(1000,0),(1000,-1),(1000,Decimal('1.5'))])
def test_invalid_samples_never_used(meters,qty):
    assert summarize_history([history(meters,qty)],'P','Cotton32S')['sample_count']==0

def test_duplicate_batches_are_not_counted_twice():
    with pytest.raises(ValueError):
        summarize_history([history(1000,batch_no='B'),history(2000,batch_no='B')],'P','Cotton32S')

def test_seven_release_scenarios_and_real_return_precedence():
    assert not beam_available_in_window('OCCUPIED',T,0,T+timedelta(hours=1),outsourced=True,expected_return_at=T+timedelta(hours=2))
    assert not beam_available_in_window('OCCUPIED',T,0,T+timedelta(hours=1),outsourced=True,expected_return_at=T,actual_return_at=T+timedelta(hours=2))
    assert beam_available_in_window('OCCUPIED',T+timedelta(days=2),0,T+timedelta(hours=1),outsourced=True,expected_return_at=T+timedelta(days=2),actual_return_at=T)
    assert not beam_available_in_window('OCCUPIED',T,0,T+timedelta(hours=1),actual_off_machine_at=T+timedelta(hours=2))
    assert beam_available_in_window('OCCUPIED',None,0,T,outsourced=True,expected_return_at=T)
    assert not beam_available_in_window('OCCUPIED',T,61,T+timedelta(hours=1))
    assert beam_available_in_window('OCCUPIED',T,60,T+timedelta(hours=1))

def test_stale_cycle_actual_dates_ignored():
    facts=dict(cycle_started_at=T,current_cycle_id='new',event_cycle_id='old',actual_off_machine_at=T+timedelta(hours=1))
    assert not beam_available_in_window('OCCUPIED',None,0,T+timedelta(days=1),**facts)
    assert not beam_available_in_window('OCCUPIED',None,0,T+timedelta(days=1),actual_off_machine_at=T-timedelta(days=1),cycle_started_at=T)
    result=beam_release_result('OCCUPIED',T+timedelta(hours=2),0,T+timedelta(days=1),**facts)
    assert result['release_source']=='EXPECTED_OFF'

@pytest.mark.parametrize('status',['UNKNOWN','MAINTENANCE','SCRAPPED'])
def test_disabled_or_unknown_never_available(status):
    assert not beam_available_in_window(status,T,0,T+timedelta(days=1))

def event(kind,at=T,cycle='C'):
    return dict(event_type=kind,occurred_at=at,cycle_id=cycle,source_system='MES',source_event_id=kind)

def test_actual_complete_loop_and_no_time_driven_transition():
    beam=dict(status='AVAILABLE',occupancy_cycle_id=None)
    for i,kind in enumerate(('DYE_STARTED','DYE_COMPLETED','MOUNT_STARTED','WEAVE_STARTED','OFF_MACHINE','TURNOVER_COMPLETED')):
        e=event(kind,T+timedelta(hours=i))
        if kind=='TURNOVER_COMPLETED':
            beam.update(actual_off_machine_at=T+timedelta(hours=4),actual_event_cycle_id='C')
        beam['status']=validate_transition(beam,e,now=T+timedelta(days=1))
        beam['occupancy_cycle_id']='C'
    assert beam['status']=='AVAILABLE'

@pytest.mark.parametrize('kind',['DYE_COMPLETED','MOUNT_STARTED','WEAVE_STARTED','OFF_MACHINE','TURNOVER_COMPLETED'])
def test_cannot_skip_actual_states(kind):
    with pytest.raises(ValueError):validate_transition(dict(status='AVAILABLE',occupancy_cycle_id='C'),event(kind),now=T)

def test_old_and_future_actual_events_rejected():
    beam=dict(status='OCCUPIED',occupancy_cycle_id='C',last_actual_event_at=T)
    for e in [event('OFF_MACHINE',T-timedelta(seconds=1)),event('OFF_MACHINE',T+timedelta(days=1)),event('OFF_MACHINE',T,cycle='old')]:
        with pytest.raises(ValueError):validate_transition(beam,e,now=T)

def test_expected_off_cannot_physically_make_empty():
    with pytest.raises(ValueError):
        validate_transition(dict(status='TURNAROUND',occupancy_cycle_id='C',expected_off_machine_at=T),event('TURNOVER_COMPLETED'),now=T)

def test_import_and_event_input_validation():
    assert BeamCreate(beam_code='B',beam_type='T').status=='UNKNOWN'
    with pytest.raises(ValidationError):BeamLifecycleEvent(**event('OFF_MACHINE',T.replace(tzinfo=None)))
    with pytest.raises(ValidationError):BeamHistoryImportRow(product_category=' ',yarn_spec='S',dye_meters=1,empty_beam_qty=1,source_system='S',source_record_id='I',batch_no='B',import_batch_id='I')


def test_repeating_mean_exact_demand_boundary():
    stats=summarize_history([history(1000,3)],'P','Cotton32S')
    assert beam_demand_quantity(1000,stats)==3
    assert beam_demand_quantity(Decimal('1000.0001'),stats)==4


def test_category_cross_model_and_no_product_code_fallback():
    rows=[history(1000),dict(history(2000), product_code='MODEL-B')]
    stats=summarize_history(rows,'P','Cotton32S')
    assert stats['sample_count']==2 and stats['meters']==1500
    assert pick_beam_meters({'groups':[stats]},product_code='P',yarn_spec='Cotton32S')['reason']=='NO_MATCH_KEY'
    assert summarize_history([dict(history(1000),product_category=None)],'MODEL-A','Cotton32S')['sample_count']==0


def test_overdue_estimate_cannot_release_physically_occupied_beam():
    now=datetime(2026,11,5,tzinfo=timezone.utc)
    old=now-timedelta(days=6)
    need=now+timedelta(days=22)
    result=beam_release_result('MOUNTING',old,120,need,now=now)
    assert not result['available']
    assert result['reason']=='OVERDUE_RELEASE_UNVERIFIED'
    assert beam_release_result('MOUNTING',now+timedelta(days=1),120,need,now=now)['available']
    assert beam_release_result('TURNAROUND',old,120,need,actual_off_machine_at=old,now=now)['available']
    assert beam_release_result('AVAILABLE',old,120,need,now=now)['available']
