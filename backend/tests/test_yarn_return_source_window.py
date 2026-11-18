"""A delta extraction window must not hide traceable historical returns."""
import asyncio
import sqlite3
from decimal import Decimal
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

from app.plugin.module_xinlan.yarn.crud import YarnCRUD
from app.plugin.module_xinlan.yarn.service import YarnService


def test_source_codes_survive_delta_pruning_without_balance_or_order_only_codes():
    db = sqlite3.connect(':memory:')
    db.executescript("""
        ATTACH DATABASE ':memory:' AS public;
        ATTACH DATABASE ':memory:' AS stg;
        CREATE TABLE stg.stg_raw_d_yarnprofile(yarnstyle text);
        INSERT INTO stg.stg_raw_d_yarnprofile VALUES ('CURRENT');
        CREATE TABLE public.xinlan_material(id integer,tenant_id text,material_code text,material_type text,source_system text);
        CREATE TABLE public.xinlan_leftover_yarn_lot(material_id integer,tenant_id text,
          source_system text,source_reference text,leftover_lot_no text);
        CREATE TABLE public.xinlan_inventory_lot(material_id integer,tenant_id text,
          source_system text,on_hand_qty numeric);
        INSERT INTO public.xinlan_material VALUES
              (1,'1','RETURNED','YARN',NULL),(2,'1','BALANCE','YARN',NULL),(3,'1','ORDER-ONLY','YARN',NULL),
              (4,'2','OTHER-TENANT','YARN',NULL),(5,'1','UNTRACEABLE','YARN',NULL);
        INSERT INTO public.xinlan_leftover_yarn_lot VALUES
          (1,'1','WMS-RETURN','42','RET-42'),(2,'1','WMS_BALANCE','43','LY-BALANCE'),
          (4,'2','WMS-RETURN','44','RET-44'),(5,'1','WMS-RETURN',NULL,'RET-45');
        INSERT INTO public.xinlan_inventory_lot VALUES (3,'1','WMS',120);
    """)
    class Session:
        async def scalar(self, statement, params):
                return params['name'] in {'stg.stg_raw_d_yarnprofile', 'public.xinlan_inventory_lot'}
        async def scalars(self, statement, params):
            rows = db.execute(str(statement), params).fetchall()
            return NS(all=lambda: [r[0] for r in rows])
    try:
        assert set(asyncio.run(YarnCRUD.yarn_source_codes(Session(),'1'))) == {'CURRENT','RETURNED','ORDER-ONLY'}
        db.execute('DELETE FROM stg.stg_raw_d_yarnprofile')
        assert set(asyncio.run(YarnCRUD.yarn_source_codes(Session(),'1'))) == {'RETURNED','ORDER-ONLY'}
    finally:
        db.close()


def test_pending_returns_are_visible_but_not_available_for_scheduling(monkeypatch):
    rows = [(NS(id=1,leftover_lot_no='RET-42',quantity=Decimal('200'),status='AVAILABLE',
        quality_level='PENDING',snapshot_at=None,source_order_no=None),NS(material_code='RETURNED'))]
    monkeypatch.setattr(YarnCRUD,'leftover_list',AsyncMock(return_value=rows))
    monkeypatch.setattr(YarnService,'leftover_usable',AsyncMock(return_value=True))
    result = asyncio.run(YarnService.leftover_list(NS(),'1'))
    assert len(result)==1
    assert Decimal(result[0]['qty'])==200 and Decimal(result[0]['available'])==0
    assert result[0]['result']=='待检'
