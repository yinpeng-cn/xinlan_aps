"""Read-only acceptance of the reported locked beam conflict; never unlock user plans."""
import asyncio
import os
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from app.plugin.module_xinlan.readiness.service import ReadinessService

@pytest.mark.skipif(not os.getenv('XINLAN_TEST_DB_URL'), reason='explicit test DB required')
def test_existing_reservation_does_not_hide_overdue_physical_occupation():
    async def run():
        engine=create_async_engine(os.environ['XINLAN_TEST_DB_URL'])
        try:
            async with AsyncSession(engine) as session:
                plan_id=await session.scalar(text("""SELECT t.plan_id FROM public.xinlan_resource_reservation r
                    JOIN public.xinlan_schedule_task t ON t.id=r.task_id AND t.tenant_id=r.tenant_id
                    JOIN public.xinlan_production_batch b ON b.id=t.batch_id AND b.tenant_id=t.tenant_id
                    WHERE r.resource_code='522609132002' AND r.resource_type='BEAM' AND r.status='HELD'
                      AND b.batch_no='PB-MW262000-P02' AND r.tenant_id='1' ORDER BY t.id DESC LIMIT 1"""))
                if not plan_id:
                    pytest.skip('Reported live reservation has been changed by its owner')
                result=await ReadinessService.plan_readiness(session,'1',plan_id)
                checks=[check for chain in result['chains'] if chain['batch_no']=='PB-MW262000-P02'
                        for check in chain['checks'] if check['key']=='beam']
                assert checks and checks[0]['state']=='bad'
                assert '522609132002' in checks[0]['detail']
                await session.rollback()
        finally:
            await engine.dispose()
    asyncio.run(run())
