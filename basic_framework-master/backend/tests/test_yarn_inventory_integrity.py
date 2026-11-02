"""Business-DB checks are opt-in and always rolled back, including policy audit."""
import asyncio
import os
from datetime import datetime,timedelta,timezone
from decimal import Decimal

import pytest
from sqlalchemy import select,text
from sqlalchemy.ext.asyncio import create_async_engine,AsyncSession

from app.core.exceptions import CustomException
from app.plugin.module_xinlan.yarn.arrivals import PurchaseArrivals
from app.plugin.module_xinlan.yarn.crud import YarnCRUD
from app.plugin.module_xinlan.yarn.model import MaterialModel,InventoryLotModel,LeftoverYarnLotModel,InTransitStockModel
from app.plugin.module_xinlan.yarn.policy import InventoryPolicy,InventoryPolicyUpdate
from app.plugin.module_xinlan.yarn.schema import PurchaseArrivalPlansSchema
from app.plugin.module_xinlan.yarn.service import YarnService

URL=os.getenv('XINLAN_ARRIVAL_TEST_DATABASE_URL')
ACTOR={'id':900001,'username':'inventory-integrity-test'}


@pytest.mark.skipif(not URL,reason='explicit rollback PG URL required')
def test_stock_returns_policy_and_confirmed_supply():
    asyncio.run(contract())


async def contract():
    engine=create_async_engine(URL)
    now=datetime.now(timezone.utc);base=990000001
    try:
        async with engine.connect() as conn:
            tx=await conn.begin()
            try:
                async with AsyncSession(bind=conn,expire_on_commit=False) as s:
                    s.add(MaterialModel(id=base,tenant_id='1',tenant_name='Rollback tenant',material_code='YARN-INTEGRITY-TEST',
                        material_name='Rollback verification',material_type='YARN',source_system='TEST',
                        quantity_unit='KG',status='ACTIVE',created_time=now,updated_time=now,version=1))
                    await s.flush()
                    for i,(source,quality,qty) in enumerate([('WMS','QUALIFIED',100),('WMS','PENDING',50),('WMS-PICKED','QUALIFIED',80)]):
                        s.add(InventoryLotModel(id=base+i,tenant_id='1',tenant_name='Rollback tenant',material_id=base,lot_no='TEST-'+str(i),
                            source_system=source,quality_status=quality,on_hand_qty=qty,status='AVAILABLE',
                            warehouse_code='WH',snapshot_at=now,source_version='TEST'))
                    for i,(source,quality,qty,status) in enumerate([
                        ('TEST','合格',20,'AVAILABLE'),('WMS_BALANCE','合格',100,'AVAILABLE'),
                        ('TEST',None,40,'AVAILABLE'),('TEST','不合格',30,'AVAILABLE'),('TEST','合格',50,'FROZEN')]):
                        s.add(LeftoverYarnLotModel(id=base+i,tenant_id='1',tenant_name='Rollback tenant',material_id=base,leftover_lot_no='RETURN-'+str(i),
                            quantity=qty,source_system=source,quality_level=quality,status=status,snapshot_at=now,
                            source_order_no='ORDER-TEST'))
                    await s.flush()
                    assert (await YarnCRUD.stock_sums(s,'1'))[base]==100
                    assert (await YarnCRUD.leftover_sums(s,'1'))[base]==20
                    rows=[r for r in await YarnService.leftover_list(s,'1') if r['code']=='YARN-INTEGRITY-TEST']
                    assert len(rows)==4 and sum(Decimal(r['available']) for r in rows)==20
                    assert next(r for r in rows if r['no']=='RETURN-2')['result']=='待检'
                    assert all(r['order']=='ORDER-TEST' for r in rows)
                    data=InventoryPolicyUpdate(safety_stock=Decimal('12.5'),purchase_lead_days=9,version=0,reason='Verified adjustment')
                    saved=await InventoryPolicy.save(s,'1',base,data,ACTOR)
                    assert saved['version']==1 and saved['change_logs'][0]['actor']==ACTOR
                    s.expire_all()
                    row=next(r for r in await YarnService.inventory_list(s,'1') if r['material_id']==base)
                    assert Decimal(row['stock'])==100 and Decimal(row['leftover'])==20
                    assert Decimal(row['safety'])==Decimal('12.5') and row['lead']==9 and row['policyVersion']==1
                    with pytest.raises(CustomException) as stale:
                        await InventoryPolicy.save(s,'1',base,data,ACTOR)
                    assert stale.value.status_code==409
                    with pytest.raises(CustomException) as foreign:
                        await InventoryPolicy.save(s,'NOT-THIS-TENANT',base,data,ACTOR)
                    assert foreign.value.status_code==404
                    for version,safety in [(1,0),(2,None)]:
                        await InventoryPolicy.save(s,'1',base,InventoryPolicyUpdate(
                            safety_stock=safety,purchase_lead_days=9,version=version,reason='Verify zero / formula'),ACTOR)
                    policy=(await InventoryPolicy.load(s,'1'))[base]
                    assert policy['safety_stock'] is None and policy['version']==3 and len(policy['change_logs'])==3
                    transit=InTransitStockModel(id=base,tenant_id='1',tenant_name='Rollback tenant',shipment_no='TEST-REQ-YARN-INTEGRITY-TEST',
                        purchase_order_no='TEST-PO',material_id=base,quantity=100,actual_received_qty=20,
                        expected_arrival_at=now+timedelta(days=2),source_system='SCM',status='PART_RECEIVED',version=1,
                        supplier_code='TEST',updated_time=now)
                    s.add(transit);await s.flush()
                    query=text('SELECT pending_qty FROM public.xinlan_purchase_supply WHERE tenant_id=\'1\' AND transit_id=:id')
                    assert await s.scalar(query,{'id':base}) is None,'request NEEDDATE cannot promise supplier arrival'
                    detail=await PurchaseArrivals.detail(s,'1',base)
                    assert not detail['arrivalConfirmed']
                    due=(now.astimezone(YarnService.LOCAL_TZ)+timedelta(days=2)).date().isoformat()
                    saved=await PurchaseArrivals.save(s,'1',base,PurchaseArrivalPlansSchema(
                        revision=detail['revision'],batches=[{'expected_date':due,'quantity':100}]))
                    assert saved['arrivalConfirmed'] and await s.scalar(query,{'id':base})==80
                    transit.quantity=120;await s.flush()
                    assert await s.scalar(query,{'id':base}) is None,'stale split cannot promise a new quantity'
                    assert not (await PurchaseArrivals.detail(s,'1',base))['arrivalConfirmed']
            finally:
                await tx.rollback()
        async with engine.connect() as c:
            assert await c.scalar(text('SELECT count(*) FROM xinlan_material WHERE id=:id'),{'id':base})==0
            assert await c.scalar(text('SELECT count(*) FROM xinlan_yarn_inventory_policy WHERE material_id=:id'),{'id':base})==0
    finally:
        await engine.dispose()
