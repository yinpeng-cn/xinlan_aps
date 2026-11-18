"""Opt-in PG checks: all writes are rolled back; COMMIT is forbidden.

Set XINLAN_TEST_DB_URL to a disposable/local test database URL. The known local
assessment fixtures are plan 486/batch 20 and TRIAL plan 490/batch 15.
"""
import asyncio
import os
import sys

import pytest
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.plugin.module_xinlan.readiness.service import ReadinessService
from app.plugin.module_xinlan.schedule.quantity_validation import assert_plan_quantities, validate_plan_quantities
from app.core.exceptions import CustomException


@pytest.mark.skipif(not os.getenv('XINLAN_TEST_DB_URL'), reason='requires explicit local PG URL')
def test_local_pg_quantity_and_due_with_rollback_only():
    async def run():
        engine = create_async_engine(os.environ['XINLAN_TEST_DB_URL'])

        @event.listens_for(engine.sync_engine, 'commit')
        def forbid_commit(conn):
            raise AssertionError('Q04/Q05 tests prohibit COMMIT')

        try:
            async with engine.connect() as conn:
                transaction = await conn.begin()
                session = AsyncSession(bind=conn, join_transaction_mode='rollback_only')
                try:
                    await session.execute(text("SET LOCAL lock_timeout='2s'"))
                    await session.execute(text("SET LOCAL statement_timeout='20s'"))
                    # PB-MW262000-P02: existing 2000m sizing task 2674 remains
                    # valid on route 691 although new plans omit that machine step.
                    assert not await validate_plan_quantities(session,'1',483,[17])
                    await session.execute(text("UPDATE public.xinlan_schedule_task_batch SET quantity=1000 WHERE tenant_id='1' AND task_id=2674 AND batch_id=17"))
                    old_sizing_issues=await validate_plan_quantities(session,'1',483,[17])
                    assert any(i['code']=='OPERATION_QUANTITY_MISMATCH' and i.get('process_operation_id')==1388 for i in old_sizing_issues)
                    await session.execute(text("UPDATE public.xinlan_schedule_task_batch SET quantity=2000 WHERE tenant_id='1' AND task_id=2674 AND batch_id=17"))
                    assert not await validate_plan_quantities(session,'1',483,[17])
                    # Fixed workshop display stages do not require machine tasks.
                    assert not await validate_plan_quantities(session, '1', 486)
                    assert (await validate_plan_quantities(session, 'other-tenant', 486))[0]['code'] == 'INVALID_PLAN'
                    for qty in (500, 1500, 0, -1):
                        await session.execute(text("UPDATE public.xinlan_schedule_task_batch SET quantity=:q WHERE tenant_id='1' AND task_id=2688"), {'q': qty})
                        with pytest.raises(CustomException):
                            await assert_plan_quantities(session, '1', 486, [20])
                    await session.execute(text("UPDATE public.xinlan_schedule_task_batch SET quantity=1000 WHERE tenant_id='1' AND task_id=2688"))
                    assert not await validate_plan_quantities(session, '1', 486)
                    assert (await ReadinessService._check_due(session, '1', dict(plan_id=490, batch_id=15)))['pending_formal_validation']
                    row = dict(plan_id=486, batch_id=20)
                    assert not (await ReadinessService._check_due(session, '1', row))['pending_formal_validation']
                    # Parent plan remains CONFIRMED; one trial task must make
                    # THIS chain pending, not a deterministic tardiness verdict.
                    await session.execute(text("UPDATE public.xinlan_schedule_task SET status='PLANNED',lock_state='UNLOCKED' WHERE tenant_id='1' AND id=2688"))
                    assert (await ReadinessService._check_due(session, '1', row))['pending_formal_validation']
                finally:
                    await session.close()
                    await transaction.rollback()
                assert (await conn.execute(text("SELECT count(*) FROM public.xinlan_schedule_task WHERE tenant_id='1' AND plan_id=486 AND id < -883000000"))).scalar_one() == 0
        finally:
            await engine.dispose()

    if sys.platform == 'win32':
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(run())
