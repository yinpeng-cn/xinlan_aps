from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.plugin.module_xinlan.resource.beam_forecast import daily_forecast

NOW = datetime(2026,11,2,8,tzinfo=timezone(timedelta(hours=8)))


def beam(i, **changes):
    values=dict(id=i,beam_type='必佳乐',status='AVAILABLE',occupancy_is_outsourced=False,
        expected_off_machine_at=None,actual_off_machine_at=None,expected_return_at=None,
        actual_return_at=None,cycle_started_at=None,occupancy_cycle_id=None,actual_event_cycle_id=None)
    values.update(changes)
    return SimpleNamespace(**values)


def task(**changes):
    values=dict(batch_id=10,beam_id=1,beam_ids=[1],beam_demand_qty=1,
                start_at=NOW+timedelta(hours=1),end_at=NOW+timedelta(hours=4),lock_state='LOCKED')
    values.update(changes)
    return values


def test_same_batch_multiple_operations_not_double_counted():
    result=daily_forecast([beam(1)],[task(),task()],NOW,2,120)
    today=result['daily_rows'][0]
    assert today['locked_demand']==1 and today['gap']==0
    assert len(result['daily_rows'])==2


def test_release_buffer_and_disabled_beams():
    beams=[beam(1,status='OCCUPIED',expected_off_machine_at=NOW+timedelta(hours=2)),
           beam(2,status='MAINTENANCE',expected_off_machine_at=NOW)]
    today=daily_forecast(beams,[task()],NOW,1,120)['daily_rows'][0]
    assert today['gap']==1 and today['expected_available']==0
    assert today['expected_release']==1


def test_unassigned_type_and_missing_quantity_are_explicit():
    result=daily_forecast([beam(1)],[task(beam_id=None,beam_ids=[],beam_demand_qty=3),
        task(batch_id=11,beam_id=None,beam_ids=[],beam_demand_qty=0)],NOW,1,0)
    unknown=next(r for r in result['daily_rows'] if r['beam_type']=='未指定轴型')
    assert unknown['locked_demand']==3 and unknown['gap'] is None
    assert result['unquantified_batches']==1


def test_outsourced_empty_snapshot_is_not_local_supply():
    row=daily_forecast([beam(1,occupancy_is_outsourced=True)],[],NOW,1,0)['daily_rows'][0]
    assert row['expected_available']==0


def test_dedicated_in_use_beam_can_continue_its_own_batch():
    row=daily_forecast([beam(1,status='OCCUPIED',current_batch_id=10)],
                       [task()],NOW,1,0)['daily_rows'][0]
    assert row['locked_demand']==1 and row['expected_available']==1 and row['gap']==0


def test_different_beams_in_same_batch_are_not_lost():
    row=daily_forecast([beam(1),beam(2)],[task(),task(beam_id=2,beam_ids=[2])],NOW,1,0)['daily_rows'][0]
    assert row['locked_demand']==2
