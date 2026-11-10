"""Integration tests against a disposable PostgreSQL container, never application settings.

Start: docker run -d --name xinlan-purchase-tests-20261102 -p 127.0.0.1:55463:5432
       -e POSTGRES_PASSWORD=purchase-tests-only -e POSTGRES_DB=purchase_tests postgres:16-alpine
"""
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import psycopg
import pytest
from pydantic import ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.exceptions import CustomException
from app.plugin.module_xinlan.yarn.crud import YarnCRUD
from app.plugin.module_xinlan.yarn.model import (
    InTransitStockModel,
    InventoryLotModel,
    MaterialModel,
    PurchaseReceiptModel,
    PurchaseRequirementModel,
)
from app.plugin.module_xinlan.yarn.schema import (
    PurchasePlanUpdateSchema,
    PurchasePlanUpsertSchema,
    PurchaseReceiptCreateSchema,
)
from app.plugin.module_xinlan.yarn.service import YarnService

# Intentionally fixed to a dedicated local container; no settings.ASYNC_DB_URI imports.
PG = "postgresql://postgres:purchase-tests-only@127.0.0.1:55463/purchase_tests"
ACTOR = {"id": 42, "username": "real-buyer"}
TABLES = [MaterialModel.__table__, PurchaseRequirementModel.__table__,
          PurchaseReceiptModel.__table__, InventoryLotModel.__table__, InTransitStockModel.__table__]


@asynccontextmanager
async def sandbox():
    engine = create_async_engine(PG.replace("postgresql://", "postgresql+asyncpg://"))
    try:
        async with engine.begin() as conn:
            assert await conn.scalar(text("select current_database()")) == "purchase_tests"
            await conn.execute(text("DROP VIEW IF EXISTS public.xinlan_purchase_supply"))
            await conn.run_sync(lambda c: MaterialModel.metadata.drop_all(c, tables=TABLES))
            await conn.run_sync(lambda c: MaterialModel.metadata.create_all(c, tables=TABLES))
        migration = (Path(__file__).parents[1] / "sql/manual/063_xinlan_purchase_plan_lifecycle.sql").read_text(encoding="utf-8")
        with psycopg.connect(PG, autocommit=True) as conn:
            conn.execute((Path(__file__).parents[1] / "sql/manual/062_xinlan_purchase_arrival_plans.sql").read_text(encoding="utf-8"))
            conn.execute(migration)
            conn.execute(migration)  # repeatable deployment
        async with AsyncSession(engine, expire_on_commit=False) as session:
            session.add(MaterialModel(id=1, tenant_id="test", material_code="Y001", material_name="Yarn",
                                      material_type="YARN", source_system="ERP-is-not-supplier"))
            await session.commit()
        yield engine
    finally:
        await engine.dispose()


async def create_plan(session, **values):
    return await YarnCRUD.upsert_purchase_plan(session, "test", PurchasePlanUpsertSchema(
        material_code="Y001", suggested_purchase_qty=10, **values), ACTOR)


def schedules():
    today = datetime.now(YarnService.LOCAL_TZ).date()
    return [{"id": str(uuid4()), "date": str(today + timedelta(days=2)), "qty": "4"},
            {"id": str(uuid4()), "date": str(today + timedelta(days=10)), "qty": "6"}]


async def ordered(session, **values):
    plan = await create_plan(session, **values)
    await YarnCRUD.update_purchase_plan(session, "test", plan.requirement_no,
                                       PurchasePlanUpdateSchema(status="submitted"), ACTOR)
    batches = schedules()
    await YarnCRUD.update_purchase_plan(session, "test", plan.requirement_no, PurchasePlanUpdateSchema(
        status="ordered", purchase_order_no="ERP/PO-009", document_date="2026-11-02", delivery_schedules=batches), ACTOR)
    return plan, batches


async def receive(session, plan, batch, quantity, **overrides):
    args = dict(quantity=Decimal(quantity), warehouse_code="WH", location_code="L1", request_id=uuid4(),
                actor=ACTOR, quality_status="QUALIFIED", receipt_no="GR-" + uuid4().hex[:12], received_at=datetime.now(timezone.utc),
                schedule_id=batch["id"], actual_lot_no=None)
    args.update(overrides)
    return await YarnCRUD.receipt_purchase_plan(session, "test", plan, **args)


@pytest.mark.parametrize("patch", [
    {"quantity": 0}, {"quantity": "0.0001"}, {"warehouse_code": " "}, {"location_code": ""},
    {"request_id": "bad"}, {"schedule_id": "bad"}, {"receipt_no": " "},
    {"received_at": "2026-11-02T12:00:00"}, {"quantity": "NaN"},
])
def test_receipt_validation(patch):
    data = dict(quality_status="QUALIFIED", quantity=1, warehouse_code="W", location_code="L", request_id=str(uuid4()),
                schedule_id=str(uuid4()), receipt_no="GR1", received_at="2020-01-02T12:00:00+08:00")
    with pytest.raises(ValidationError):
        PurchaseReceiptCreateSchema(**(data | patch))


def test_lifecycle_persistence_and_real_output(monkeypatch):
    monkeypatch.setattr(YarnCRUD, "tenant_name", AsyncMock(return_value="Test tenant"))

    async def run():
        async with sandbox() as engine:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                plan = await create_plan(session, plan_no="CLIENT-FAKE", supplier_code="S01", unit_price=None,
                                         horizon=14, source="库存缺口", urgency="urgent", remark="actual remark")
                assert UUID(plan.requirement_no).version == 4 and plan.requirement_no != "CLIENT-FAKE"
                assert plan.required_at is None and plan.suggested_order_at is None
                await session.commit()
                session.expire_all()
                output = (await YarnService.purchase_plan_list(session, "test"))[0]
                assert output["supplier"] == "S01" and output["unitPrice"] is None and output["amount"] is None
                assert output["latestDate"] is None and output["expectedDate"] is None
                assert output["purchaseOrderNo"] is None and output["documentDate"] is None
                assert output["source"] == "库存缺口" and output["remark"] == "actual remark"
                assert output["generatedAt"] and output["operator"] == ACTOR["username"]
                plan_no = output["planNo"]
                assert await YarnCRUD.update_purchase_plan(session, "other", plan_no, PurchasePlanUpdateSchema(status="submitted"), ACTOR) is None
                await YarnCRUD.update_purchase_plan(session, "test", plan_no, PurchasePlanUpdateSchema(status="submitted"), ACTOR)
                with pytest.raises(CustomException):
                    await YarnCRUD.update_purchase_plan(session, "test", plan_no, PurchasePlanUpdateSchema(status="ordered"), ACTOR)
                with pytest.raises(CustomException):
                    await YarnCRUD.update_purchase_plan(session, "test", plan_no, PurchasePlanUpdateSchema(status="draft"), ACTOR)
                batches = schedules()
                with pytest.raises(CustomException):
                    await YarnCRUD.update_purchase_plan(session, "test", plan_no, PurchasePlanUpdateSchema(
                        status="ordered", purchase_order_no="REAL", document_date="2026-11-02", delivery_schedules=batches[:1]), ACTOR)
                await YarnCRUD.update_purchase_plan(session, "test", plan_no, PurchasePlanUpdateSchema(
                    status="ordered", purchase_order_no="PO/EXTERNAL/123", document_date="2026-11-02", delivery_schedules=batches), ACTOR)
                output = (await YarnService.purchase_plan_list(session, "test"))[0]
                assert output["purchaseOrderNo"] == "PO/EXTERNAL/123" and output["documentDate"] == "2026-11-02"
                assert output["expectedDate"] == batches[0]["date"]
                assert {x["event"] for x in output["changeLogs"]} == {"created", "submitted", "ordered"}
                assert await YarnCRUD.purchase_demand_sums(session, "test") == {1: (Decimal(4), Decimal(10), Decimal(10))}
                await session.commit()
    asyncio.run(run())


def test_receipt_idempotency_batch_allocation_and_rollback(monkeypatch):
    monkeypatch.setattr(YarnCRUD, "tenant_name", AsyncMock(return_value="Test tenant"))

    async def run():
        async with sandbox() as engine:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                plan, batches = await ordered(session)
                plan_no = plan.requirement_no
                request_id, occurred = uuid4(), datetime.now(timezone.utc)
                args = dict(request_id=request_id, receipt_no="GR-REAL-1", received_at=occurred, actual_lot_no="REAL-LOT")
                result = await receive(session, plan_no, batches[1], "2", **args)
                assert not result[2] and plan.received_qty == 2 and plan.status == "PART_RECEIVED"
                await session.commit()
                # Retry after commit, including an equivalent timezone offset.
                replay = await receive(session, plan_no, batches[1], "2", **(args | {"received_at": occurred.astimezone(YarnService.LOCAL_TZ)}))
                assert replay[2] and plan.received_qty == 2
                with pytest.raises(CustomException):
                    await receive(session, plan_no, batches[1], "1", **args)
                with pytest.raises(CustomException):
                    await receive(session, plan_no, batches[1], "2", receipt_no="GR-REAL-1")
                with pytest.raises(CustomException):
                    await receive(session, plan_no, batches[0], "5")
                assert await YarnCRUD.purchase_demand_sums(session, "test") == {1: (Decimal(4), Decimal(8), Decimal(8))}
                # A second real receipt can increase the same actual lot under a row lock.
                await receive(session, plan_no, batches[1], "4", actual_lot_no="REAL-LOT")
                await receive(session, plan_no, batches[0], "4")
                output = (await YarnService.purchase_plan_list(session, "test"))[0]
                assert output["status"] == "received" and len(output["receipts"]) == 3
                assert output["receipts"][0]["receipt_no"] == "GR-REAL-1"
                assert {x["event"] for x in output["changeLogs"]} >= {"receipt"}
                assert await session.scalar(select(func.sum(InventoryLotModel.on_hand_qty))) == 10
                assert await session.scalar(select(func.count()).select_from(InventoryLotModel)) == 2
                assert await YarnCRUD.purchase_demand_sums(session, "test") == {}
                await session.rollback()  # second and third receipt, inventory, schedules and audit all roll back
            async with AsyncSession(engine) as session:
                row = await YarnCRUD.locked_plan(session, "test", plan_no)
                assert row.received_qty == 2 and Decimal(row.delivery_schedules[1]["received_qty"]) == 2
                assert await session.scalar(select(func.sum(InventoryLotModel.on_hand_qty))) == 2
                assert await session.scalar(select(func.count()).select_from(PurchaseReceiptModel)) == 1
    asyncio.run(run())


def test_state_version_and_real_history(monkeypatch):
    monkeypatch.setattr(YarnCRUD, "tenant_name", AsyncMock(return_value="Test tenant"))

    async def run():
        async with sandbox() as engine:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                plan = await create_plan(session)
                with pytest.raises(CustomException):
                    await receive(session, plan.requirement_no, schedules()[0], "1")
                for patch in [dict(status="ordered"), dict(status="partial"), dict(status="received"),
                              dict(received_qty=1), dict(version=99, remark="stale")]:
                    with pytest.raises(CustomException):
                        await YarnCRUD.update_purchase_plan(session, "test", plan.requirement_no, PurchasePlanUpdateSchema(**patch), ACTOR)
                await YarnCRUD.update_purchase_plan(session, "test", plan.requirement_no, PurchasePlanUpdateSchema(unit_price="12.5000", version=1), ACTOR)
                assert plan.version == 2
                await YarnCRUD.update_purchase_plan(session, "test", plan.requirement_no, PurchasePlanUpdateSchema(unit_price=None, required_at=None), ACTOR)
                assert plan.unit_price is None
                await YarnCRUD.update_purchase_plan(session, "test", plan.requirement_no, PurchasePlanUpdateSchema(status="cancelled"), ACTOR)
                with pytest.raises(CustomException):
                    await YarnCRUD.update_purchase_plan(session, "test", plan.requirement_no, PurchasePlanUpdateSchema(status="draft"), ACTOR)
                assert await YarnCRUD.purchase_demand_sums(session, "test") == {}
                assert YarnService._reservation_out({"plan_status": "CONFIRMED"})["planConfirmed"]
                assert not YarnService._reservation_out({"plan_status": "DRAFT"})["planConfirmed"]
                assert YarnService._history_series(None) is None
    asyncio.run(run())


def test_concurrent_receipts_and_overreceipt(monkeypatch):
    monkeypatch.setattr(YarnCRUD, "tenant_name", AsyncMock(return_value="Test tenant"))

    async def run():
        async with sandbox() as engine:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                plan, batches = await ordered(session)
                plan_no = plan.requirement_no
                await session.commit()
            request_id, occurred = uuid4(), datetime.now(timezone.utc)

            async def attempt(qty, request, receipt):
                async with AsyncSession(engine, expire_on_commit=False) as session:
                    async with session.begin():
                        return await receive(session, plan_no, batches[0], qty, request_id=request,
                                             receipt_no=receipt, received_at=occurred)
            results = await asyncio.gather(attempt("2", request_id, "GR-CONCURRENT"), attempt("2", request_id, "GR-CONCURRENT"))
            assert sorted(result[2] for result in results) == [False, True]
            results = await asyncio.gather(attempt("2", uuid4(), "GR-NEXT-1"), attempt("2", uuid4(), "GR-NEXT-2"), return_exceptions=True)
            assert sum(isinstance(result, CustomException) for result in results) == 1
            async with AsyncSession(engine) as session:
                assert await session.scalar(select(func.sum(InventoryLotModel.on_hand_qty))) == 4
                assert await session.scalar(select(func.count()).select_from(PurchaseReceiptModel)) == 2
                row = await YarnCRUD.locked_plan(session, "test", plan_no)
                assert row.received_qty == 4
    asyncio.run(run())


def test_draft_snapshot_refresh_requires_version(monkeypatch):
    monkeypatch.setattr(YarnCRUD, "tenant_name", AsyncMock(return_value="Test tenant"))

    async def run():
        async with sandbox() as engine:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                row = await create_plan(session, demand=5, available_qty=1, shortage_qty=4)
                plan_no = row.requirement_no
                with pytest.raises(CustomException):
                    await create_plan(session, plan_no=plan_no, demand=6, available_qty=2)
                row = await create_plan(session, plan_no=plan_no, demand=6, available_qty=2, shortage_qty=4, version=1)
                assert row.gross_required_qty == 6 and row.available_qty == 2 and row.version == 2
                assert any(log["field"] == "gross_required_qty" and log["event"] == "updated" for log in row.change_logs)
                with pytest.raises(CustomException):
                    await create_plan(session, plan_no=plan_no, demand=7, version=1)
                await YarnCRUD.update_purchase_plan(session, "test", plan_no, PurchasePlanUpdateSchema(status="submitted"), ACTOR)
                with pytest.raises(CustomException):
                    await create_plan(session, plan_no=plan_no, demand=7, version=row.version)
    asyncio.run(run())


def test_future_receipt_and_external_inventory_are_rejected(monkeypatch):
    monkeypatch.setattr(YarnCRUD, "tenant_name", AsyncMock(return_value="Test tenant"))
    with pytest.raises(ValidationError):
        PurchaseReceiptCreateSchema(quality_status="QUALIFIED", quantity=1, warehouse_code="W", location_code="L", request_id=uuid4(),
            schedule_id=uuid4(), receipt_no="FUTURE", received_at=datetime.now(timezone.utc)+timedelta(days=1))

    async def run():
        async with sandbox() as engine:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                row, batches = await ordered(session)
                external = InventoryLotModel(tenant_id="test", lot_no="ERP-LOT", material_id=1,
                    warehouse_code="WH", location_code="L1", on_hand_qty=100, quality_status="QUALIFIED",
                    source_system="WMS", source_version="ERP-SNAPSHOT", status="AVAILABLE")
                session.add(external)
                await session.commit()
                audit_size = len(row.change_logs)
                with pytest.raises(CustomException):
                    await receive(session, row.requirement_no, batches[0], "1", actual_lot_no="ERP-LOT")
                with pytest.raises(CustomException):
                    await receive(session, row.requirement_no, batches[0], "1", received_at=datetime.now(timezone.utc)+timedelta(days=1))
                assert external.on_hand_qty == 100 and row.received_qty == 0 and len(row.change_logs) == audit_size
                assert await session.scalar(select(func.count()).select_from(PurchaseReceiptModel)) == 0
    asyncio.run(run())


def test_inventory_keeps_real_trial_demand_without_fake_history(monkeypatch):
    from app.plugin.module_xinlan.yarn.policy import InventoryPolicy
    monkeypatch.setattr(InventoryPolicy, "load", AsyncMock(return_value={}))
    material = MaterialModel(id=1, tenant_id="test", material_code="Y001", material_name="Yarn",
                             material_type="YARN", source_system="ERP")
    pending = {"production_order_no": "PROD1", "product_name": "Fabric", "yarn_usage": "warp",
               "reserved_qty": Decimal(3), "plan_status": "DRAFT", "planned_use_at": datetime.now(timezone.utc)}
    for method, result in {
        "get_yarn_materials": [material], "material_profiles": {}, "supplier_suggestions": {1:["S1"]},
        "scheme_reservations_by_material": {1:[pending]}, "stock_sums": {1:Decimal(2)},
        "stock_balances": {1:{"book":Decimal(2),"returned":Decimal(0),"usable":Decimal(2)}},
        "leftover_sums": {}, "purchase_demand_sums": {1:(Decimal(7),Decimal(8),Decimal(9))},
    }.items():
        monkeypatch.setattr(YarnCRUD, method, AsyncMock(return_value=result))
    monkeypatch.setattr(YarnService, "leftover_usable", AsyncMock(return_value=True))
    monkeypatch.setattr(YarnService, "purchase_inbound_usable", AsyncMock(return_value=True))
    monkeypatch.setattr(YarnService, "safety_rules", AsyncMock(return_value=(Decimal(3),Decimal(1))))
    output = asyncio.run(YarnService.inventory_list(None, "test"))[0]
    assert output["supplier"] is None and output["supplierSuggestions"] == ["S1"] and output["history"] == []
    assert Decimal(output["demand7"]) == 3 and Decimal(output["reserved"]) == 3
    assert Decimal(output["purchaseSupply7"]) == 7
    assert not output["orders"][0]["planConfirmed"] and output["orders"][0]["phase"] == "pending"


@pytest.mark.parametrize("erp_status", ["SHIPPED", "RECEIVED", "CANCELLED"])
def test_erp_any_status_suppresses_local_and_blocks_receipt(monkeypatch, erp_status):
    monkeypatch.setattr(YarnCRUD, "tenant_name", AsyncMock(return_value="Test tenant"))

    async def run():
        async with sandbox() as engine:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                row, batches = await ordered(session)
                before = (await session.execute(text("SELECT pending_qty,status FROM public.xinlan_purchase_supply WHERE transit_id<0 ORDER BY expected_arrival_at"))).all()
                assert before == [(Decimal(4), "SENT"), (Decimal(6), "SENT")]
                await YarnService.receive_purchase_plan(session, "test", row.requirement_no,
                    PurchaseReceiptCreateSchema(quality_status="QUALIFIED", quantity=1, warehouse_code="WH", location_code="L1",
                        request_id=uuid4(), receipt_no="GR-BEFORE-ERP", received_at=datetime.now(timezone.utc),
                        schedule_id=batches[1]["id"]), ACTOR)
                assert await session.scalar(text("SELECT sum(pending_qty) FROM public.xinlan_purchase_supply WHERE transit_id<0")) == 9
                erp = InTransitStockModel(tenant_id="test", shipment_no="SHIP1", purchase_order_no="ERP/PO-009",
                    material_id=1, quantity=10, actual_received_qty=10 if erp_status=="RECEIVED" else 0,
                    expected_arrival_at=datetime.now(timezone.utc), status=erp_status)
                session.add(erp)
                await session.flush()
                assert await session.scalar(text("SELECT count(*) FROM public.xinlan_purchase_supply WHERE transit_id<0")) == 0
                assert await session.scalar(text("SELECT count(*) FROM public.xinlan_purchase_supply WHERE transit_id>0")) == 1
                assert await YarnCRUD.purchase_demand_sums(session, "test") == {}
                with pytest.raises(CustomException):
                    await receive(session, row.requirement_no, batches[0], "1")
                assert row.received_qty == 1
                assert await session.scalar(select(func.sum(InventoryLotModel.on_hand_qty))) == 1
    asyncio.run(run())


def test_concurrent_same_po_material_only_registers_once(monkeypatch):
    monkeypatch.setattr(YarnCRUD, "tenant_name", AsyncMock(return_value="Test tenant"))

    async def run():
        async with sandbox() as engine:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                names = []
                for _ in range(2):
                    row = await create_plan(session)
                    names.append(row.requirement_no)
                    await YarnCRUD.update_purchase_plan(session, "test", row.requirement_no, PurchasePlanUpdateSchema(status="submitted"), ACTOR)
                await session.commit()
            async def register(name):
                async with AsyncSession(engine, expire_on_commit=False) as session:
                    async with session.begin():
                        return await YarnCRUD.update_purchase_plan(session, "test", name, PurchasePlanUpdateSchema(
                            status="ordered", purchase_order_no="DUPLICATE-PO", document_date="2026-11-02",
                            delivery_schedules=schedules()), ACTOR)
            outcomes = await asyncio.gather(*(register(name) for name in names), return_exceptions=True)
            assert sum(isinstance(item, CustomException) for item in outcomes) == 1
            async with AsyncSession(engine) as session:
                assert await session.scalar(select(func.count()).select_from(PurchaseRequirementModel).where(PurchaseRequirementModel.status=="SENT")) == 1
                assert await session.scalar(text("SELECT sum(pending_qty) FROM public.xinlan_purchase_supply")) == 10
    asyncio.run(run())


def test_supplier_top8_are_material_scoped_actual_history(monkeypatch):
    monkeypatch.setattr(YarnCRUD, "tenant_name", AsyncMock(return_value="Test tenant"))

    async def run():
        async with sandbox() as engine:
            async with AsyncSession(engine) as session:
                for i in range(10):
                    for n in range(2 if i==9 else 1):
                        session.add(InTransitStockModel(tenant_id="test", shipment_no=f"SHIP-{i}-{n}",
                            purchase_order_no=f"PO-{i}", material_id=1, supplier_code=f"S{i}", quantity=1,
                            expected_arrival_at=datetime.now(timezone.utc), status="RECEIVED"))
                session.add(InTransitStockModel(tenant_id="another", shipment_no="OTH", purchase_order_no="OTH",
                    material_id=1, supplier_code="WRONG-TENANT", quantity=1, expected_arrival_at=datetime.now(timezone.utc)))
                await session.flush()
                result = await YarnCRUD.supplier_suggestions(session, "test")
                assert len(result[1]) == 8 and result[1][0] == "S9" and "WRONG-TENANT" not in result[1]
    asyncio.run(run())


def test_manual_migration_upgrades_legacy_without_inventing_history():
    async def run():
        async with sandbox() as engine:
            original_time = datetime(2020, 1, 2, tzinfo=timezone.utc)
            async with AsyncSession(engine) as session:
                session.add(PurchaseRequirementModel(tenant_id="test", requirement_no="LEGACY-PLAN", material_id=1,
                    gross_required_qty=10, available_qty=0, shortage_qty=10, suggested_purchase_qty=10,
                    received_qty=0, required_at=original_time, status="SENT", supplier_code="REAL-SUPPLIER",
                    created_time=original_time))
                await session.commit()
            migration = (Path(__file__).parents[1]/"sql/manual/063_xinlan_purchase_plan_lifecycle.sql").read_text(encoding="utf-8")
            with psycopg.connect(PG, autocommit=True) as conn:
                conn.execute("DROP VIEW public.xinlan_purchase_supply")
                for column in ["unit_price", "horizon", "source", "urgency", "remark", "purchase_order_no", "document_date", "change_logs", "delivery_schedules"]:
                    # All identifiers are fixed test literals, never application input.
                    conn.execute(f"ALTER TABLE public.xinlan_purchase_requirement DROP COLUMN {column}")
                conn.execute("ALTER TABLE public.xinlan_purchase_requirement ALTER COLUMN required_at SET NOT NULL")
                conn.execute(migration)
                conn.execute(migration)
            async with AsyncSession(engine) as session:
                row = await YarnCRUD.locked_plan(session, "test", "LEGACY-PLAN")
                assert row.created_time == original_time and row.supplier_code == "REAL-SUPPLIER"
                assert row.purchase_order_no is None and row.document_date is None and row.unit_price is None
                assert row.change_logs == [] and row.delivery_schedules == []
                assert await session.scalar(text("SELECT count(*) FROM public.xinlan_purchase_supply WHERE transit_id<0")) == 0
    asyncio.run(run())


def test_failed_receipt_insert_rolls_back_inventory_audit_and_plan(monkeypatch):
    monkeypatch.setattr(YarnCRUD, "tenant_name", AsyncMock(return_value="Test tenant"))

    async def run():
        async with sandbox() as engine:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                row, batches = await ordered(session)
                plan_no, original_log_count = row.requirement_no, len(row.change_logs)
                await session.commit()
            with psycopg.connect(PG, autocommit=True) as conn:
                conn.execute("""CREATE OR REPLACE FUNCTION public.test_reject_receipt() RETURNS trigger
                    LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'injected receipt storage failure'; END; $$;
                    CREATE TRIGGER test_reject_receipt BEFORE INSERT ON public.xinlan_purchase_receipt
                    FOR EACH ROW EXECUTE FUNCTION public.test_reject_receipt();""")
            from sqlalchemy.exc import DBAPIError
            with pytest.raises(DBAPIError):
                async with AsyncSession(engine) as session:
                    async with session.begin():
                        await receive(session, plan_no, batches[0], "1")
            async with AsyncSession(engine) as session:
                row = await YarnCRUD.locked_plan(session, "test", plan_no)
                assert row.received_qty == 0 and row.status == "SENT" and len(row.change_logs) == original_log_count
                assert all(Decimal(batch["received_qty"]) == 0 for batch in row.delivery_schedules)
                assert await session.scalar(select(func.count()).select_from(InventoryLotModel)) == 0
                assert await session.scalar(select(func.count()).select_from(PurchaseReceiptModel)) == 0
    asyncio.run(run())


def test_actor_comes_from_authenticated_user():
    from types import SimpleNamespace
    from fastapi import HTTPException
    from app.plugin.module_xinlan.yarn.controller import authenticated_actor
    assert authenticated_actor(SimpleNamespace(user=SimpleNamespace(id=42, username="auth-user"))) == {"id":42,"username":"auth-user"}
    with pytest.raises(HTTPException):
        authenticated_actor(SimpleNamespace(user=None))


@pytest.mark.parametrize("quality", ["PENDING", "UNQUALIFIED"])
def test_nonqualified_receipt_does_not_create_usable_stock(monkeypatch, quality):
    monkeypatch.setattr(YarnCRUD, "tenant_name", AsyncMock(return_value="Test tenant"))

    async def run():
        async with sandbox() as engine:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                row, batches = await ordered(session)
                await receive(session, row.requirement_no, batches[0], "1", quality_status=quality, actual_lot_no="REAL-Q-LOT")
                assert await YarnCRUD.stock_sums(session, "test") == {}
                assert await session.scalar(select(InventoryLotModel.on_hand_qty)) == 1
                output = (await YarnService.purchase_plan_list(session, "test"))[0]
                assert output["receipts"][0]["quality_status"] == quality
                with pytest.raises(CustomException):
                    await receive(session, row.requirement_no, batches[0], "1", quality_status="QUALIFIED", actual_lot_no="REAL-Q-LOT")
                assert row.received_qty == 1
    asyncio.run(run())


def test_receipt_quality_must_be_explicit():
    with pytest.raises(ValidationError):
        PurchaseReceiptCreateSchema(quantity=1, warehouse_code="WH", location_code="L1", request_id=uuid4(),
            schedule_id=uuid4(), receipt_no="GR-NO-Q", received_at=datetime.now(timezone.utc))
