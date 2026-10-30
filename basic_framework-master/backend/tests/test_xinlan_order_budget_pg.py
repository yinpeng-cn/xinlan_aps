"""Opt-in local PG confirmation tests. No COMMIT; all fixtures are rolled back."""
import asyncio
import os
import sys
from decimal import Decimal
import pytest
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from app.core.exceptions import CustomException
from app.plugin.module_xinlan.production_batch.service import ProductionBatchService
from app.plugin.module_xinlan.production_batch.schema import ProductionBatchConfirmSchema
from app.plugin.module_xinlan.production_batch.quantity_budget import assert_order_budget

@pytest.mark.skipif(not os.getenv('XINLAN_TEST_DB_URL'),reason='explicit local PG required')
def test_confirmations_share_order_budget_and_parent_lock():
    async def run():
        engine=create_async_engine(os.environ['XINLAN_TEST_DB_URL'])
        @event.listens_for(engine.sync_engine,'commit')
        def no_commit(conn): raise AssertionError('budget tests forbid COMMIT')
        try:
            async with engine.connect() as conn:
                outer=await conn.begin()
                session=AsyncSession(bind=conn,join_transaction_mode='rollback_only')
                try:
                    await session.execute(text("SET LOCAL lock_timeout='2s'"))
                    base=(await session.execute(text("SELECT b.production_order_id,b.route_id,p.production_order_no FROM public.xinlan_production_batch b JOIN public.xinlan_production_order p ON p.id=b.production_order_id AND p.tenant_id=b.tenant_id WHERE b.tenant_id='1' AND b.id=20"))).mappings().one()
                    oid=base['production_order_id']
                    qty=await session.scalar(text("SELECT coalesce(sum(quantity),0) FROM public.xinlan_production_batch WHERE tenant_id='1' AND production_order_id=:oid AND status NOT IN ('MATERIAL_WAIT','DRAFT','PROPOSED','CANCELLED','CANCELED','REPLACED','SUPERSEDED')"),{'oid':oid})
                    await session.execute(text("UPDATE public.xinlan_production_order SET quantity=:qty WHERE tenant_id='1' AND id=:oid"),{'qty':qty+1000,'oid':oid})
                    for bid in (-930001,-930002):
                        await session.execute(text("INSERT INTO public.xinlan_production_batch(id,tenant_id,tenant_name,batch_no,production_order_id,route_id,quantity,status,version) VALUES(:bid,'1','budget rollback test',:name,:oid,:route,600,'MATERIAL_WAIT',1)"),{'bid':bid,'name':f'BUDGET-ROLLBACK-{abs(bid)}','oid':oid,'route':base['route_id']})
                    await ProductionBatchService.confirm_batch(session,'1',-930001,ProductionBatchConfirmSchema(),None)
                    with pytest.raises(CustomException,match='累计'):
                        await ProductionBatchService.confirm_batch(session,'1',-930002,ProductionBatchConfirmSchema(),None)
                    assert await session.scalar(text("SELECT status FROM public.xinlan_production_batch WHERE id=-930002 AND tenant_id='1'"))=='MATERIAL_WAIT'
                    # Exactly the remaining 400 is accepted, counted once on retry.
                    await session.execute(text("UPDATE public.xinlan_production_batch SET quantity=400 WHERE id=-930002 AND tenant_id='1'"))
                    await ProductionBatchService.confirm_batch(session,'1',-930002,ProductionBatchConfirmSchema(),None)
                    await assert_order_budget(session,'1',[oid])
                    # Whole-order endpoint must reject a new pending unit once full.
                    await session.execute(text("UPDATE public.xinlan_production_batch SET status='MATERIAL_WAIT',quantity=401 WHERE id=-930002 AND tenant_id='1'"))
                    with pytest.raises(CustomException,match='累计'):
                        await ProductionBatchService.confirm_order(session,'1',base['production_order_no'],ProductionBatchConfirmSchema(),None)
                    assert await session.scalar(text("SELECT status FROM public.xinlan_production_batch WHERE id=-930002 AND tenant_id='1'"))=='MATERIAL_WAIT'
                    # A second connection cannot bypass the parent lock held above.
                    async with engine.connect() as other:
                        tx=await other.begin()
                        try:
                            await other.execute(text("SET LOCAL lock_timeout='300ms'"))
                            with pytest.raises(Exception,match='lock timeout'):
                                await other.execute(text("SELECT id FROM public.xinlan_production_order WHERE tenant_id='1' AND id=:oid FOR UPDATE"),{'oid':oid})
                        finally: await tx.rollback()
                finally:
                    await session.close()
                    await outer.rollback()
            async with engine.connect() as check:
                assert await check.scalar(text("SELECT count(*) FROM public.xinlan_production_batch WHERE tenant_id='1' AND id IN (-930001,-930002)"))==0
                await check.rollback()
        finally: await engine.dispose()
    if sys.platform=='win32': asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(run())
