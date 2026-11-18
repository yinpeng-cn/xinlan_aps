"""Opt-in integration regression. All changes, including approvals, are rolled back."""
import asyncio
import os

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.exceptions import CustomException
from app.plugin.module_xinlan.schedule.schema import ScheduleUnlockBatchSchema
from app.plugin.module_xinlan.schedule.unlock_approval import submit, decide, history


@pytest.mark.skipif(not os.getenv('XINLAN_TEST_DB_URL'), reason='requires explicit test database URL')
def test_persisted_approval_preserves_then_atomically_releases_resources():
    asyncio.run(check_approval())


async def check_approval():
    engine = create_async_engine(os.environ['XINLAN_TEST_DB_URL'])
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            # Use another existing complete locked plan, never the user's MW262000 plan.
            plan = await session.scalar(text('''SELECT t.plan_id FROM public.xinlan_schedule_task t
                WHERE t.tenant_id='1' AND t.status NOT IN ('CANCELLED','CANCELED')
                GROUP BY t.plan_id HAVING bool_and(t.lock_state='LOCKED' AND t.status='SCHEDULED')
                AND count(*) BETWEEN 2 AND 16
                AND NOT bool_or(t.batch_id IN (SELECT id FROM public.xinlan_production_batch
                    WHERE tenant_id='1' AND batch_no LIKE 'PB-MW262000%'))
                ORDER BY t.plan_id DESC LIMIT 1'''))
            assert plan, 'requires a complete locked plan for rollback-only regression'
            ids = list((await session.scalars(text('''SELECT id FROM public.xinlan_schedule_task
                WHERE tenant_id='1' AND plan_id=:p AND lock_state='LOCKED' ORDER BY id'''), dict(p=plan))).all())
            before = dict((await session.execute(text("SELECT id,status FROM public.xinlan_resource_reservation WHERE tenant_id='1'"))).all())
            held = set((await session.scalars(text("SELECT id FROM public.xinlan_resource_reservation WHERE tenant_id='1' AND status='HELD' AND task_id=ANY(:ids)"),dict(ids=ids))).all())
            assert held
            count = len(await history(session,'1'))
            data = ScheduleUnlockBatchSchema(task_ids=ids,reason='审批事务回滚验证')
            sibling = await session.scalar(text('''SELECT t.id FROM public.xinlan_schedule_task t
                WHERE t.tenant_id='1' AND t.id=ANY(:ids) AND EXISTS (
                    SELECT 1 FROM public.xinlan_schedule_task s WHERE s.tenant_id=t.tenant_id
                    AND s.plan_id=t.plan_id AND s.batch_id=t.batch_id AND s.id<>t.id
                    AND s.lock_state='LOCKED') LIMIT 1'''),dict(ids=ids))
            assert sibling, 'fixture must contain multiple locked steps in one chain'
            with pytest.raises(CustomException) as incomplete:
                await submit(session,'1',ScheduleUnlockBatchSchema(task_ids=[sibling],reason='不完整链路申请验证'),None)
            assert incomplete.value.status_code==400

            async with session.begin_nested() as savepoint:
                req = await submit(session,'1',data,None)
                assert req['status']=='PENDING'
                assert dict((await session.execute(text("SELECT id,status FROM public.xinlan_resource_reservation WHERE tenant_id='1'"))).all())==before
                assert await session.scalar(text("SELECT bool_and(lock_state='LOCKED') FROM public.xinlan_schedule_task WHERE tenant_id='1' AND id=ANY(:ids)"),dict(ids=ids))
                with pytest.raises(CustomException):
                    await submit(session,'1',data,None)
                with pytest.raises(CustomException):
                    await decide(session,'1',req['requestNo'],True,None,['普通用户'])
                with pytest.raises(CustomException):
                    await decide(session,'other-tenant',req['requestNo'],True,None,['系统管理员'])
                rejected = await decide(session,'1',req['requestNo'],False,None,['系统管理员'])
                assert rejected['request']['status']=='REJECTED'
                assert dict((await session.execute(text("SELECT id,status FROM public.xinlan_resource_reservation WHERE tenant_id='1'"))).all())==before
                with pytest.raises(CustomException):
                    await decide(session,'1',req['requestNo'],True,None,['系统管理员'])
                await savepoint.rollback()

            async with session.begin_nested() as savepoint:
                req = await submit(session,'1',data,None)
                await session.execute(text('UPDATE public.xinlan_schedule_task SET version=version+1 WHERE tenant_id=\'1\' AND id=:i'),dict(i=ids[0]))
                with pytest.raises(CustomException):
                    await decide(session,'1',req['requestNo'],True,None,['系统管理员'])
                assert dict((await session.execute(text("SELECT id,status FROM public.xinlan_resource_reservation WHERE tenant_id='1'"))).all())==before
                await savepoint.rollback()

            req = await submit(session,'1',data,None)
            approved = await decide(session,'1',req['requestNo'],True,None,['系统管理员'])
            assert approved['released'] and approved['request']['status']=='APPROVED'
            assert all(t['lock_state']=='UNLOCKED' and t['status']=='PLANNED' for t in approved['tasks'])
            after = dict((await session.execute(text("SELECT id,status FROM public.xinlan_resource_reservation WHERE tenant_id='1'"))).all())
            assert {i for i in before if before[i]!=after[i]}==held
            assert all(after[i]=='RELEASED' for i in held)
            await session.rollback()
            assert len(await history(session,'1'))==count
            assert dict((await session.execute(text("SELECT id,status FROM public.xinlan_resource_reservation WHERE tenant_id='1'"))).all())==before
            print(f'Rollback verified: {len(ids)} tasks, {len(held)} reservations; pending/reject/approve/roles/tenant/version/replay')
    finally:
        await engine.dispose()
