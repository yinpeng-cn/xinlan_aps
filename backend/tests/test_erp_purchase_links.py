"""ERP enrichment: read-only business DB projection; mutations tested only in purchase_tests."""
import asyncio
from decimal import Decimal
from uuid import uuid4
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import CustomException
from app.plugin.module_xinlan.yarn.erp_purchase_links import summarize, load_erp_purchase_links
from app.plugin.module_xinlan.yarn.crud import YarnCRUD
from app.plugin.module_xinlan.yarn.schema import PurchasePlanUpdateSchema
from test_yarn_purchase_lifecycle import sandbox, create_plan, receive, ACTOR


def test_multiple_contracts_prices_and_unknown_receipts():
    result = summarize([
        dict(req_qty=10, price=20, notbuy=10, contract_no="C1", supplier="S1"),
        dict(req_qty=15, price=22, notbuy=15, contract_no="C2", supplier="S2"),
    ], [])
    assert result["qty"] == 25
    assert result["contractNumbers"] == ["C1", "C2"]
    assert result["supplier"] == "S1 / S2"
    assert result["unitPrice"] is None and result["amount"] is None
    assert result["receiptEvidenceMissing"] and result["status"] == "erp_requested"
    assert len(result["sourceWarnings"]) == 2


def test_actual_receipts_override_stale_notbuy_without_inventing_delivery_date():
    result = summarize([dict(req_qty=10, notbuy=10, price=22,
        created_at="2026-09-19T09:20:00+08:00", required_at="2026-09-26")],
        [dict(quantity=10)])
    assert result["received"] == 10 and result["status"] == "received"
    assert result["sourceUnpurchasedQty"] == 10
    assert result["documentDateKind"] == "申请日期"
    assert result["documentDate"] == "2026-09-19"
    assert result["requirementDate"] == "2026-09-26"
    assert result["latestDate"] is None and result["expectedDate"] is None
    assert result["amount"] == 220


def test_bulk_resolver_does_not_multiply_receipts_and_blocks_manual_inventory(monkeypatch):
    monkeypatch.setattr(YarnCRUD, "tenant_name", AsyncMock(return_value="Test tenant"))
    async def run():
        async with sandbox() as engine:
            async with engine.begin() as conn:
                # The fixed sandbox URL targets only the disposable purchase_tests database.
                assert await conn.scalar(text("select current_database()")) == "purchase_tests"
                await conn.execute(text("CREATE SCHEMA IF NOT EXISTS stg"))
                definitions = {
                    "stg_clean_material": "id int,tenant_id text,material_code text",
                    "stg_clean_purchase_requirement": "tenant_id text,requirement_no text,material_id int",
                    "stg_raw_srm_buy_yarnreq": "id text,code text,create_time timestamp,needdate date,bill_status text,in_status text",
                    "stg_raw_srm_buy_yarnreqdtl": "id text,mid text,seq_no int,yarnstyle text,pono text,gongyingshang text,req_qty numeric,notbuy numeric,price numeric,unit text,wuliaotype text,shazhi text,yarncolor text",
                    "stg_raw_srm_wms_yarnin": "id text,code text,in_time timestamp,stock text,requist_no text",
                    "stg_raw_srm_wms_yarnindtl": "mid text,place_name text,barcode text,report_res text,inqty numeric,qty numeric,yarnstyle text",
                }
                for name, fields in definitions.items():
                    await conn.execute(text(f"CREATE TABLE stg.{name} ({fields})"))
            try:
                async with AsyncSession(engine, expire_on_commit=False) as session:
                    plan = await create_plan(session)
                    plan.requirement_no = "REQ-Y001"
                    await session.flush()
                    for sql in [
                        "INSERT INTO stg.stg_clean_material VALUES(1,'test','Y001')",
                        "INSERT INTO stg.stg_clean_purchase_requirement VALUES('test','REQ-Y001',1)",
                        "INSERT INTO stg.stg_raw_srm_buy_yarnreq VALUES('H','REQ','2026-09-19 09:20','2026-09-26','未处理','未入库')",
                        "INSERT INTO stg.stg_raw_srm_buy_yarnreqdtl VALUES('D1','H',1,'Y001','C1','S1',4,4,22,'kg','纱','30S','白')",
                        "INSERT INTO stg.stg_raw_srm_buy_yarnreqdtl VALUES('D2','H',2,'Y001','C2','S2',6,6,24,'kg','纱','30S','白')",
                        "INSERT INTO stg.stg_raw_srm_wms_yarnin VALUES('W','RCV','2026-09-20','WH','REQ')",
                        "INSERT INTO stg.stg_raw_srm_wms_yarnindtl VALUES('W','BIN','LOT','合格',10,10,'Y001')",
                    ]:
                        await session.execute(text(sql))
                    output = (await load_erp_purchase_links(session, 'test', ['REQ-Y001']))['REQ-Y001']
                    assert output['qty'] == Decimal(10) and output['received'] == Decimal(10)
                    assert len(output['sourceDetails']) == 2 and len(output['receipts']) == 1
                    assert output['status'] == 'received' and output['unitPrice'] is None
                    assert output['sourceCreatedAt'].endswith('+08:00')
                    assert await load_erp_purchase_links(session, 'other', ['REQ-Y001']) == {}
                    with pytest.raises(CustomException, match='只读'):
                        await YarnCRUD.update_purchase_plan(session, 'test', plan.requirement_no,
                            PurchasePlanUpdateSchema(status='submitted'), ACTOR)
                    with pytest.raises(CustomException, match='禁止重复'):
                        await receive(session, plan.requirement_no, {'id':str(uuid4())}, '1')
                    await session.rollback()
            finally:
                async with engine.begin() as conn:
                    for name in reversed(definitions):
                        await conn.execute(text(f"DROP TABLE stg.{name}"))
    asyncio.run(run())
