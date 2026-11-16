"""Opt-in verification against the existing local formal allocation; rollback only."""
import asyncio
import os
import sys
import pytest
from sqlalchemy import text,event
from sqlalchemy.ext.asyncio import create_async_engine,AsyncSession
from app.plugin.module_xinlan.readiness.service import ReadinessService

@pytest.mark.skipif(not os.getenv('XINLAN_TEST_DB_URL'),reason='requires explicit local PG URL')
def test_actual_allocation_survives_missing_history_without_writing_resources():
    async def run():
        engine=create_async_engine(os.environ['XINLAN_TEST_DB_URL'])
        @event.listens_for(engine.sync_engine,'commit')
        def forbid(conn):raise AssertionError('No COMMIT in executed allocation test')
        try:
            async with engine.connect() as conn:
                tx=await conn.begin()
                db=AsyncSession(bind=conn,join_transaction_mode='rollback_only')
                try:
                    await db.execute(text("SET LOCAL lock_timeout='2s'"))
                    original=(await db.execute(text("SELECT id,task_no,status,start_at,end_at FROM public.xinlan_schedule_task WHERE tenant_id='1' AND id=2688"))).mappings().one()
                    held=[dict(r) for r in (await db.execute(text("SELECT * FROM public.xinlan_resource_reservation WHERE tenant_id='1' AND task_id=2688"))).mappings()]
                    context=dict(held_reservations=held,selected=[])
                    task=dict(original,task_id=original['id'])
                    # Current source fixture is formally planned, not executed.
                    # It must not receive an exception merely for being LOCKED.
                    assert await ReadinessService._executed_beam_check(db,'1',task,context) is None
                    await db.execute(text("UPDATE public.xinlan_schedule_task SET status='RUNNING' WHERE tenant_id='1' AND id=2688"))
                    task['status']='RUNNING'
                    check=await ReadinessService._check_beam(db,'1',dict(param={}),task,context)
                    assert check['state']=='ok' and check['demand_status']=='EXECUTION_FACT'
                    assert check['allocated_beam_codes']==['512609153011']
                    assert not check['history_recalculated']
                    assert context['selected']==[]
                    after=[dict(r) for r in (await db.execute(text("SELECT * FROM public.xinlan_resource_reservation WHERE tenant_id='1' AND task_id=2688"))).mappings()]
                    assert sorted(held,key=lambda r:r['id'])==sorted(after,key=lambda r:r['id'])
                    await db.execute(text("UPDATE public.xinlan_schedule_task SET status='COMPLETED' WHERE tenant_id='1' AND id=2688"))
                    task['status']='COMPLETED'
                    assert (await ReadinessService._check_beam(db,'1',dict(param={}),task,dict(held_reservations=[],selected=[])))['state']=='ok'
                finally:
                    await db.close()
                    await tx.rollback()
                restored=(await conn.execute(text("SELECT status FROM public.xinlan_schedule_task WHERE tenant_id='1' AND id=2688"))).scalar_one()
                assert restored==original['status']
        finally:await engine.dispose()
    if sys.platform=='win32':asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(run())
