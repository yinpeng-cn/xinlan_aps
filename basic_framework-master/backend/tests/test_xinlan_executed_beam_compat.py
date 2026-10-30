"""Old execution allocations survive missing newly introduced history fields."""
import asyncio
from datetime import datetime,timedelta,timezone
from unittest.mock import AsyncMock,MagicMock,patch
import pytest
from app.plugin.module_xinlan.readiness.service import ReadinessService

NOW=datetime(2026,10,30,tzinfo=timezone.utc)

def session_for(status='RUNNING',execution=True,assigned=True,beam_status='OCCUPIED'):
    facts=dict(id=1,status=status,execution_fact=execution,beam_demand_qty=1,
               start_at=NOW,end_at=NOW+timedelta(hours=2))
    a,b=MagicMock(),MagicMock()
    a.mappings.return_value.first.return_value=facts
    b.mappings.return_value.all.return_value=[dict(id=2,beam_code='B1',status=beam_status)] if assigned else []
    session=MagicMock();session.execute=AsyncMock(side_effect=[a,b])
    return session

def context(other=False):
    own=dict(resource_type='BEAM',resource_code='B1',task_id=1,status='HELD',
             reserved_from=NOW,reserved_to=NOW+timedelta(hours=2))
    return dict(held_reservations=[own]+([dict(own,task_id=9)] if other else []),selected=[])

def task(status='RUNNING'):
    return dict(task_id=1,status=status,start_at=NOW,end_at=NOW+timedelta(hours=2))

def test_existing_execution_does_not_query_history_or_allocate_again():
    async def run():
        with patch('app.plugin.module_xinlan.schedule.service.ScheduleService._beam_demand_from_history',
                   new=AsyncMock()) as history:
            check=await ReadinessService._check_beam(session_for(),'1',dict(param={}),task(),context())
        assert check['state']=='ok' and check['demand_status']=='EXECUTION_FACT'
        assert check['allocated_beam_codes']==['B1'] and not check['history_recalculated']
        history.assert_not_awaited()
    asyncio.run(run())

@pytest.mark.parametrize('execution,assigned',[(False,True),(True,False)])
def test_no_execution_or_no_numbered_allocation_is_not_grandfathered(execution,assigned):
    assert asyncio.run(ReadinessService._executed_beam_check(
        session_for(execution=execution,assigned=assigned),'1',task(),context())) is None

@pytest.mark.parametrize('case',['conflict','maintenance','released'])
def test_real_running_resource_problems_are_still_blocked(case):
    c=context(other=case=='conflict')
    if case=='released':c['held_reservations']=[]
    check=asyncio.run(ReadinessService._executed_beam_check(
        session_for(beam_status='MAINTENANCE' if case=='maintenance' else 'OCCUPIED'),'1',task(),c))
    assert check['state']=='bad' and check['reservations_preserved']

def test_completed_history_is_not_rechecked_against_beams_current_reuse():
    check=asyncio.run(ReadinessService._executed_beam_check(
        session_for(status='COMPLETED',beam_status='MAINTENANCE'),'1',task('COMPLETED'),context(other=True)))
    assert check['state']=='ok'

def test_trial_never_gets_execution_exception():
    session=MagicMock()
    assert asyncio.run(ReadinessService._executed_beam_check(session,'1',task('PLANNED'),context())) is None
    session.execute.assert_not_called()

def test_queries_require_same_tenant_formal_confirmation_and_valid_feedback():
    async def run():
        s=session_for(execution=False)
        await ReadinessService._executed_beam_check(s,'tenant-A',task('SCHEDULED'),context())
        sql=str(s.execute.call_args.args[0])
        assert 'p.confirmed_at IS NOT NULL' in sql and 'pr.is_valid=true' in sql
        assert 'pr.reported_at<=now()' in sql and 'pr.tenant_id=t.tenant_id' in sql
        assert s.execute.call_args.args[1]==dict(tenant='tenant-A',task=1)
    asyncio.run(run())
