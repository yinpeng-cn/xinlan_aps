"""Opt-in real PG integration. Every mutation is rolled back, never run migration here."""
import asyncio
import os
import sys
from datetime import datetime,timedelta,timezone
from pathlib import Path
from uuid import uuid4
from decimal import Decimal
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine,AsyncSession
from app.plugin.module_xinlan.resource.beam_history import import_history,history_statistics,beam_demand_quantity
from app.plugin.module_xinlan.resource.beam_lifecycle import apply_beam_event
from app.plugin.module_xinlan.resource.schema import BeamHistoryImportRow,BeamLifecycleEvent,BeamUpdate
from app.plugin.module_xinlan.resource.service import ResourceService,pick_beam_meters

URL=os.getenv('XINLAN_BEAM_TEST_DATABASE_URL')
pytestmark=pytest.mark.skipif(not URL,reason='requires explicit isolated rollback PG test URL')

def test_real_history_lifecycle_and_formal_reservation_preservation():
    if sys.platform=='win32':asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(run_database_contract())

async def run_database_contract():
    engine=create_async_engine(URL)
    marker='QBEAM-'+uuid4().hex[:16]
    result={}
    try:
      async with engine.connect() as conn:
        tx=await conn.begin()
        try:
          session=AsyncSession(bind=conn,expire_on_commit=False)
          required=await session.scalar(text("SELECT count(*) FROM information_schema.columns WHERE table_schema='public' AND table_name='xinlan_beam_usage_history' AND column_name='product_category'"))
          assert required==1,'Apply coordinated migration 052 before PG regression'
          rows=[BeamHistoryImportRow(product_category=marker,product_code='MODEL-'+str(i),yarn_spec=' Cotton 32S ',dye_meters=meters,
            empty_beam_qty=1,source_system='Q01_TEST',source_record_id=marker+str(i),batch_no=marker+str(i),import_batch_id=marker) for i,meters in enumerate([1000,2000,5000])]
          imported=await import_history(session,'1',rows)
          assert (await import_history(session,'1',rows))['ids']==imported['ids']
          baseline=await history_statistics(session,'1',product_category=marker,yarn_spec='COTTON32S')
          picked=pick_beam_meters(baseline,product_category=marker,yarn_spec='Cotton32S')
          assert picked['sample_count']==3 and beam_demand_quantity(5000,picked)==2
          assert pick_beam_meters(baseline,product_code=marker,yarn_spec='COTTON32S')['meters'] is None
          # Different models in the same category contribute to the same mean.
          assert picked['sample_ids']==imported['ids']
          duplicate=rows[0].model_copy(update={'source_record_id':marker+'OTHER'})
          with pytest.raises(ValueError):await import_history(session,'1',[duplicate])
          with pytest.raises(ValueError):await import_history(session,'1',[rows[0].model_copy(update={'dye_meters':Decimal('999')})])
          revised=rows[0].model_copy(update={'revision':2,'dye_meters':Decimal('2000')})
          await import_history(session,'1',[revised])
          changed=pick_beam_meters(await history_statistics(session,'1'),product_category=marker,yarn_spec='COTTON32S')
          assert changed['meters']==3000
          result['history']={'ids':imported['ids'],'meters':picked['meters_decimal'],'demand':2,'revised_mean':changed['meters_decimal']}
          beam_id=await session.scalar(text("""INSERT INTO public.xinlan_beam(tenant_id,tenant_name,beam_code,beam_type,status,version)
            VALUES ('1','rollback test',:code,'TEST','UNKNOWN',1) RETURNING id"""),{'code':marker})
          now=datetime.now(timezone.utc)-timedelta(days=2)
          def evt(kind,index,**extra):
            return BeamLifecycleEvent(event_type=kind,source_system='Q02_TEST',source_event_id=marker+':'+str(index),cycle_id=marker,occurred_at=now+timedelta(hours=index),**extra)
          with pytest.raises(Exception) as blocked:
            await ResourceService.save_beam(session,'1',BeamUpdate(status='AVAILABLE'),beam_id)
          assert '生命周期' in str(blocked.value) or '实际织轴状态' in str(blocked.value)
          first=evt('EMPTY_VERIFIED',0)
          assert (await apply_beam_event(session,'1',beam_id,first,None))['status']=='AVAILABLE'
          assert (await apply_beam_event(session,'1',beam_id,first,None))['replayed']
          same_in_china=first.model_copy(update={'occurred_at':first.occurred_at.astimezone(timezone(timedelta(hours=8)))})
          assert (await apply_beam_event(session,'1',beam_id,same_in_china,None))['replayed']
          with pytest.raises(ValueError):await apply_beam_event(session,'1',beam_id,first.model_copy(update={'cycle_id':'OTHER'}),None)
          statuses=[]
          for i,kind in enumerate(['DYE_STARTED','DYE_COMPLETED','MOUNT_STARTED','WEAVE_STARTED'],1):
            statuses.append((await apply_beam_event(session,'1',beam_id,evt(kind,i,outsourced=True),None))['status'])
          with pytest.raises(ValueError):await apply_beam_event(session,'1',beam_id,evt('OFF_MACHINE',3),None)
          # Link only an isolated reservation to a real confirmed task; never mutate that task.
          task=await session.scalar(text("SELECT t.id FROM public.xinlan_schedule_task t JOIN public.xinlan_schedule_plan p ON p.id=t.plan_id WHERE t.tenant_id='1' AND p.status='CONFIRMED' AND t.status<>'CANCELLED' LIMIT 1"))
          assert task,'need one existing confirmed task for preserved reservation regression'
          rid=await session.scalar(text("""INSERT INTO public.xinlan_resource_reservation(tenant_id,task_id,resource_type,resource_code,reserved_qty,reserved_from,reserved_to,status)
            VALUES ('1',:task,'BEAM',:code,1,:s,:e,'HELD') RETURNING id"""),{'task':task,'code':marker,'s':now+timedelta(hours=5),'e':now+timedelta(hours=20)})
          before=(await session.execute(text("SELECT status,reserved_from,reserved_to FROM public.xinlan_resource_reservation WHERE id=:id"),{'id':rid})).first()
          off=await apply_beam_event(session,'1',beam_id,evt('OFF_MACHINE',6),None)
          assert off['status']=='TURNAROUND'
          # External actual off alone must not produce an empty beam.
          with pytest.raises(ValueError):await apply_beam_event(session,'1',beam_id,evt('TURNOVER_COMPLETED',7),None)
          returned=await apply_beam_event(session,'1',beam_id,evt('RETURNED',8),None,60)
          assert any(c['reservation_id']==rid for c in returned['reservation_conflicts'])
          assert returned['reservations_preserved']
          with pytest.raises(ValueError):await apply_beam_event(session,'1',beam_id,evt('TURNOVER_COMPLETED',8),None,60)
          done=await apply_beam_event(session,'1',beam_id,evt('TURNOVER_COMPLETED',9),None,60)
          assert done['status']=='AVAILABLE'
          after=(await session.execute(text("SELECT status,reserved_from,reserved_to FROM public.xinlan_resource_reservation WHERE id=:id"),{'id':rid})).first()
          assert tuple(before)==tuple(after)
          result['lifecycle']={'statuses':statuses+['TURNAROUND','AVAILABLE'],'event_replay':True,'reservation_preserved':rid,'late_return_conflicts':returned['reservation_conflicts']}
          with pytest.raises(ValueError):await apply_beam_event(session,'1',beam_id,evt('DYE_STARTED',10),None)
          # Raw candidate mapping is read-only and can be created in this rollback transaction.
          sql_path=Path(__file__).resolve().parents[3]/'node_red_aps_safe_migration/053_beam_oracle_event_candidates.sql'
          await session.execute(text(sql_path.read_text(encoding='utf-8')))
          blocked_count=await session.scalar(text("SELECT count(*) FROM stg.v_beam_oracle_event_candidates WHERE blocking_reason IS NOT NULL"))
          result['oracle_candidates_blocked']=blocked_count
          await session.close()
        finally:
          await tx.rollback()
      async with engine.connect() as verify:
        assert await verify.scalar(text("SELECT count(*) FROM public.xinlan_beam WHERE beam_code=:code"),{'code':marker})==0
        assert await verify.scalar(text("SELECT count(*) FROM public.xinlan_beam_usage_history WHERE source_record_id LIKE :code"),{'code':marker+'%'})==0
        assert await verify.scalar(text("SELECT count(*) FROM public.xinlan_beam_lifecycle_event WHERE source_event_id LIKE :code"),{'code':marker+'%'})==0
      result['rolled_back']=True
      target=Path(__file__).resolve().parents[3]/'tmp/beam_database_verified.json'
      import json
      target.write_text(json.dumps(result,ensure_ascii=False,default=str,indent=2),encoding='utf-8')
    finally:
      await engine.dispose()
