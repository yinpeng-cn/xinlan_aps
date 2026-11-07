"""Opt-in rollback-only acceptance of the complete generation path and beam window."""
import asyncio
import os
import pytest
from sqlalchemy import text, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from app.plugin.module_xinlan.schedule.schema import ScheduleGenerateSchema
from app.plugin.module_xinlan.schedule.service import ScheduleService
from app.plugin.module_xinlan.readiness.service import ReadinessService
from app.plugin.module_xinlan.resource.service import ResourceService
from app.plugin.module_xinlan.resource.model import BeamModel
from app.plugin.module_xinlan.equipment.model import MachineModel, ScheduleTaskModel
from unittest.mock import AsyncMock, patch


@pytest.mark.skipif(not os.getenv('XINLAN_TEST_DB_URL'), reason='requires explicit rollback test DB URL')
def test_generation_jointly_selects_machine_with_available_beams_and_full_next_window():
    asyncio.run(check())


async def check():
    engine=create_async_engine(os.environ['XINLAN_TEST_DB_URL'])
    try:
        async with AsyncSession(engine,expire_on_commit=False) as s:
            if await s.scalar(text("SELECT status FROM public.xinlan_production_batch WHERE id=17 AND tenant_id='1'")) != 'READY':
                pytest.skip('Live batch 17 is already scheduled; do not unlock user plans for a generation fixture')
            before=(await s.execute(text("SELECT id,status,lock_state FROM public.xinlan_schedule_task WHERE tenant_id='1' ORDER BY id"))).all()
            plan=await ScheduleService.generate_plan(s,'1',ScheduleGenerateSchema(
                plan_name='联合选轴回滚验收',production_order_no='MW262000',batch_ids=[17]),None)
            print('joint result',plan['summary']['joint_beam_selection'])
            assert plan['summary']['joint_beam_selection']['missing_after']==0
            result=await ReadinessService.plan_readiness(s,'1',plan['id'])
            beam_checks=[c for chain in result['chains'] if chain['batch_no']=='PB-MW262000-P02'
                         for c in chain['checks'] if c['key']=='beam']
            assert beam_checks and all(c['state']=='ok' for c in beam_checks)
            await s.rollback()
            assert (await s.execute(text("SELECT id,status,lock_state FROM public.xinlan_schedule_task WHERE tenant_id='1' ORDER BY id"))).all()==before
            row=await s.scalar(select(BeamModel).where(BeamModel.tenant_id=='1',BeamModel.beam_code=='512609153009'))
            usage=(await ResourceService._beam_schedule_usage(s,'1',[row]))[row.id]
            assert usage['next_start_at'] < usage['next_weaving_start_at'] < usage['next_release_at']
            assert usage['next_task_id']==2784
            print('Full HELD window',usage['next_start_at'],usage['next_release_at'],'rollback verified')
            # Formal support-resource selection also honors the published switch.
            task=await s.scalar(select(ScheduleTaskModel).where(ScheduleTaskModel.tenant_id=='1',
                ScheduleTaskModel.batch_id==17,ScheduleTaskModel.status=='PLANNED').order_by(ScheduleTaskModel.id.desc()))
            machine=await s.scalar(select(MachineModel).where(MachineModel.tenant_id=='1',MachineModel.machine_code=='3009'))
            task.machine_id=machine.id
            await s.execute(text("UPDATE public.xinlan_beam SET compatible_machine_types='[\"TEST-INCOMPATIBLE\"]'::jsonb WHERE tenant_id='1'"))
            task_id, machine_id = task.id, machine.id
            await s.flush()
            s.expire_all()
            task=await s.get(ScheduleTaskModel,task_id)
            machine=await s.get(MachineModel,machine_id)
            for flag in (True,False):
                with patch('app.plugin.module_xinlan.schedule.service.get_json_param',
                           new=AsyncMock(return_value={'resource':{'beam_type_strict_check':flag,'beam_turnaround_hours':2}})):
                    resources=await ScheduleService._task_support_resources(s,'1',task,machine,soft=True)
                assert any(kind=='BEAM' for kind,code in resources) is (not flag)
            await s.rollback()
            print('Confirmation selector strict on/off verified; beam changes rolled back')
    finally:
        await engine.dispose()
