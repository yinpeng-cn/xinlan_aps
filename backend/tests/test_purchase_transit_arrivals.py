"""Opt-in PG contract checks; all changed rows and schedules are rolled back."""
import asyncio
import os
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select,text
from sqlalchemy.ext.asyncio import create_async_engine,AsyncSession

from app.core.exceptions import CustomException
from app.plugin.module_xinlan.yarn.arrivals import PurchaseArrivals as Arrivals
from app.plugin.module_xinlan.yarn.model import InTransitStockModel
from app.plugin.module_xinlan.yarn.schema import PurchaseArrivalPlansSchema
from app.plugin.module_xinlan.yarn.service import YarnService
from app.plugin.module_xinlan.schedule.service import ScheduleService

URL=os.getenv('XINLAN_ARRIVAL_TEST_DATABASE_URL')


def test_pledges_respect_order_and_planned_date():
    now=datetime.now(timezone.utc)
    claims={1:[dict(production_order_no='A-01',planned_use_at=now,reserved_qty=80,plan_status='CONFIRMED'),
               dict(production_order_no='B-01',planned_use_at=now,reserved_qty=80,plan_status='DRAFT')]}
    supply={1:[dict(expected_arrival_at=now,pending_qty=100,order_no='B'),
               dict(expected_arrival_at=now+timedelta(days=1),pending_qty=100,order_no=None)]}
    result=ScheduleService._pledge_purchase_inbound(supply,claims,{}, {})
    assert result[(1,'a')]==0 and result[(1,'b')]==80


def test_transit_receipt_status_is_independent_of_lateness(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from app.plugin.module_xinlan.yarn.crud import YarnCRUD

    eta = datetime.now(timezone.utc) - timedelta(days=2)
    yarn = SimpleNamespace(material_code="Y1")
    rows = [
        (SimpleNamespace(id=i, status="DELAYED", quantity=Decimal(100),
                         actual_received_qty=Decimal(received), expected_arrival_at=eta,
                         purchase_order_no=f"PO-{i}", supplier_code="SUP", order_no=None,
                         source_system="ERP"), yarn)
        for i, received in enumerate((0, 20, 100), 1)
    ]
    monkeypatch.setattr(YarnCRUD, "transit_list", AsyncMock(return_value=rows))
    monkeypatch.setattr(Arrivals, "plans", AsyncMock(return_value={}))

    async def run():
        results = await YarnService.transit_list(None, "test")
        assert [(r["status"], r["delayed"], Decimal(r["remaining"])) for r in results] == [
            ("shipping", True, 100), ("partial", True, 80), ("received", False, 0),
        ]
        assert [r["id"] for r in await YarnService.transit_list(None, "test", "delayed")] == [1, 2]
        assert [r["id"] for r in await YarnService.transit_list(None, "test", "partial")] == [2]

    asyncio.run(run())


@pytest.mark.skipif(not URL,reason='requires explicit rollback PG test URL')
def test_plans_status_revision_and_supply():
    asyncio.run(database_contract())


@pytest.mark.skipif(not URL,reason='requires explicit rollback PG test URL')
def test_full_dashboard_and_refresh_http(monkeypatch):
    # Exercise the real router, real database and response serialization together.
    # Authentication alone is injected in this isolated test app, never the running server.
    from app.config.setting import settings
    monkeypatch.setattr(settings,'OPERATION_LOG_RECORD',False)
    asyncio.run(dashboard_http_contract())


async def dashboard_http_contract():
    from fastapi import FastAPI
    from httpx import ASGITransport,AsyncClient
    from app.api.v1.module_system.auth.schema import AuthSchema
    from app.core.dependencies import db_getter
    from app.plugin.module_xinlan.yarn.controller import YarnRouter
    engine=create_async_engine(URL)
    try:
        async with AsyncSession(engine) as session:
            app=FastAPI();app.include_router(YarnRouter,prefix='/api/v1/xinlan')
            async def db():yield session
            async def auth():return AuthSchema(db=session,tenant_id='1')
            app.dependency_overrides[db_getter]=db
            for route in app.routes:
                for dependency in getattr(getattr(route,'dependant',None),'dependencies',[]):
                    if dependency.name=='auth':app.dependency_overrides[dependency.call]=auth
            async with AsyncClient(transport=ASGITransport(app=app),base_url='http://test') as client:
                r=await client.get('/api/v1/xinlan/yarn/dashboard')
                assert r.status_code==200,r.text
                data=r.json()['data']
                assert all(isinstance(data[k],list) for k in ['materials','transits','leftovers','purchasePlans'])
                for scope in ['transits','inventory','leftovers','purchase-plans']:
                    r=await client.post('/api/v1/xinlan/yarn/sync/'+scope)
                    assert r.status_code==200,r.text
                    assert r.json()['data']['status']=='SUCCESS'
    finally:
        await engine.dispose()


async def database_contract():
    engine=create_async_engine(URL)
    try:
        async with engine.connect() as conn:
            tx=await conn.begin()
            try:
                async with AsyncSession(bind=conn,expire_on_commit=False) as s:
                    row=await s.scalar(select(InTransitStockModel).where(InTransitStockModel.tenant_id=='1').order_by(InTransitStockModel.id).with_for_update())
                    assert row is not None
                    row.quantity=Decimal(100);row.actual_received_qty=Decimal(20);row.status='PART_RECEIVED'
                    row.expected_arrival_at=datetime.now(timezone.utc)+timedelta(days=2)
                    await s.flush()
                    detail=await Arrivals.detail(s,'1',row.id)
                    tomorrow=(datetime.now(YarnService.LOCAL_TZ)+timedelta(days=1)).date().isoformat()
                    later=(datetime.now(YarnService.LOCAL_TZ)+timedelta(days=5)).date().isoformat()
                    data=PurchaseArrivalPlansSchema(revision=detail['revision'],batches=[
                        dict(expected_date=tomorrow,quantity=30),dict(expected_date=later,quantity=70)])
                    saved=await Arrivals.save(s,'1',row.id,data)
                    assert [b['remaining'] for b in saved['batches']]==[10,70]
                    supply=(await s.execute(text('SELECT pending_qty FROM public.xinlan_purchase_supply WHERE tenant_id=\'1\' AND transit_id=:id ORDER BY expected_arrival_at'),dict(id=row.id))).scalars().all()
                    assert supply==[10,70]
                    with pytest.raises(CustomException) as conflict:await Arrivals.save(s,'1',row.id,data)
                    assert conflict.value.status_code==409
                    bad=PurchaseArrivalPlansSchema(revision=saved['revision'],batches=[dict(expected_date=later,quantity=99)])
                    with pytest.raises(CustomException) as invalid:await Arrivals.save(s,'1',row.id,bad)
                    assert invalid.value.status_code==400
                    with pytest.raises(CustomException) as foreign:await Arrivals.detail(s,'NOT-THIS-TENANT',row.id)
                    assert foreign.value.status_code==404
                    rows=await YarnService.transit_list(s,'1','partial');r=next(r for r in rows if r['id']==row.id)
                    assert Decimal(r['remaining'])==80 and r['line'] is None and len(r['batches'])==2
                    row.actual_received_qty=Decimal(50);await s.flush()
                    d=await Arrivals.detail(s,'1',row.id);assert [b['remaining'] for b in d['batches']]==[0,50]
                    # ERP quantity changes invalidate the old split and fall back to current source quantity.
                    row.quantity=Decimal(120);await s.flush()
                    d=await Arrivals.detail(s,'1',row.id);assert d['plansStale'] and len(d['batches'])==1 and d['remaining']==70
                    v=await s.scalar(text('SELECT sum(pending_qty) FROM public.xinlan_purchase_supply WHERE tenant_id=\'1\' AND transit_id=:id'),dict(id=row.id));assert v is None
                    row.expected_arrival_at=datetime.now(timezone.utc)-timedelta(days=3);await s.flush()
                    pending=next(r for r in await YarnService.transit_list(s,'1') if r['id']==row.id)
                    assert pending['status']=='partial' and not pending['arrivalConfirmed'] and pending['eta'] is None
                    row.actual_received_qty=Decimal(120);await s.flush()
                    assert any(r['id']==row.id for r in await YarnService.transit_list(s,'1','received'))
                    row.status='CANCELLED';await s.flush()
                    assert all(r['id']!=row.id for r in await YarnService.transit_list(s,'1'))
                    # Exercise the actual Node-RED cleaning SQL with two materials and multiple receipts.
                    codes=(await s.execute(text('SELECT material_code FROM stg.stg_clean_material ORDER BY id LIMIT 2'))).scalars().all()
                    assert len(codes)==2
                    await s.execute(text("INSERT INTO stg.stg_raw_srm_buy_yarnreq(id,code,needdate) VALUES (99990001,'ARRIVAL-TEST-REQ',now())"))
                    for index,code in enumerate(codes):
                        await s.execute(text("""INSERT INTO stg.stg_raw_srm_buy_yarnreqdtl(id,mid,yarnstyle,pono,gongyingshang,req_qty)
                          VALUES (:id,99990001,:code,'ARRIVAL-TEST-PO','TEST-SUP',:qty)"""),dict(id='ARRIVAL-D'+str(index),code=code,qty=100*(index+1)))
                    for index in range(2):
                        await s.execute(text("""INSERT INTO stg.stg_raw_srm_wms_yarnin(id,code,requist_no,in_time,qty_in)
                          VALUES (:id,:code,'ARRIVAL-TEST-REQ',now(),999999)"""),dict(id=99990002+index,code='ARRIVAL-RECEIPT-'+str(index)))
                    for index,(mid,code,qty) in enumerate([(99990002,codes[0],10),(99990003,codes[0],15),(99990002,codes[1],40)]):
                        await s.execute(text("""INSERT INTO stg.stg_raw_srm_wms_yarnindtl(id,mid,yarnstyle,inqty)
                          VALUES (:id,:mid,:code,:qty)"""),dict(id='ARRIVAL-R'+str(index),mid=mid,code=code,qty=qty))
                    sql=(Path(__file__).resolve().parents[2]/'node_red_aps_safe_migration/99_all_in_one_corrected.sql').read_text(encoding='utf8')
                    start=sql.index('TRUNCATE TABLE stg.stg_clean_in_transit_stock;')
                    clean=sql[start:sql.index('WITH del AS (',start)]
                    # asyncpg prepared statements require one command at a time.
                    for statement in clean.split(';'):
                        if statement.strip():await s.execute(text(statement))
                    checked=(await s.execute(text("SELECT quantity,actual_received_qty FROM stg.stg_clean_in_transit_stock WHERE purchase_order_no='ARRIVAL-TEST-PO' ORDER BY quantity"))).all()
                    assert checked==[(100,25),(200,40)]
                    # Multiple actual receipts are shown with their own receipt numbers.
                    row.shipment_no='ARRIVAL-TEST-REQ-'+codes[0]
                    row.material_id=await s.scalar(text('SELECT id FROM public.xinlan_material WHERE tenant_id=\'1\' AND material_code=:code'),dict(code=codes[0]))
                    await s.flush()
                    d=await Arrivals.detail(s,'1',row.id)
                    assert len(d['receipts'])==2 and sum(r['quantity'] for r in d['receipts'])==25
            finally:
                await tx.rollback()
    finally:
        await engine.dispose()
