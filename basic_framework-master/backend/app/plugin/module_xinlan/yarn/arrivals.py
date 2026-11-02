"""Purchase arrival schedules and ERP receipt traceability (protocol section 7)."""
import hashlib
from datetime import datetime, timezone, timedelta
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import CustomException
from .model import InTransitStockModel

LOCAL_TZ = timezone(timedelta(hours=8))


class PurchaseArrivals:
    @staticmethod
    def confirmed(row, plans):
        # SCM.expected_arrival_at is migrated from NEEDDATE (request need date),
        # not a supplier commitment. Only a valid explicitly saved split confirms it.
        return ((bool(plans) and sum((p['quantity'] for p in plans), Decimal(0)) == row.quantity)
                or (not plans and row.source_system not in {None, 'SCM'}))
    @staticmethod
    async def plans(session: AsyncSession, tenant_id: str, ids: list[int]) -> dict:
        if not ids:
            return {}
        rows = (await session.execute(text("""
            SELECT p.id,b.id transit_id,p.planned_arrival_at expected_arrival_at,p.planned_qty quantity
            FROM public.xinlan_purchase_arrival_plan p
            JOIN public.xinlan_in_transit_stock b ON b.tenant_id=p.tenant_id
              AND b.shipment_no=p.shipment_no AND b.material_id=p.material_id
              AND b.purchase_order_no=p.purchase_order_no
            WHERE p.tenant_id=:tenant AND b.id=ANY(:ids) AND p.status NOT IN ('CANCELLED','CANCELED')
            ORDER BY p.planned_arrival_at,p.id
        """), {'tenant': tenant_id, 'ids': ids})).mappings().all()
        result = {}
        for row in rows:
            result.setdefault(row['transit_id'], []).append(dict(row))
        return result

    @staticmethod
    def split(row, plans: list[dict]) -> tuple[list[dict], bool]:
        stale = bool(plans) and sum((p['quantity'] for p in plans), Decimal(0)) != row.quantity
        if not plans or stale:
            plans = [dict(id=None, quantity=row.quantity, expected_arrival_at=row.expected_arrival_at)]
        received = max(Decimal(0), row.actual_received_qty or Decimal(0))
        result = []
        for p in plans:
            applied = min(received, p['quantity'])
            received -= applied
            result.append(dict(id=p['id'], qty=p['quantity'], received=applied,
                remaining=p['quantity']-applied,
                eta=p['expected_arrival_at'].astimezone(LOCAL_TZ).date().isoformat()))
        return result, stale

    @staticmethod
    def revision(row, plans: list[dict]) -> str:
        value = (row.quantity, row.actual_received_qty, row.expected_arrival_at, row.status,
                 row.version, [(p['id'], p['quantity'], p['expected_arrival_at']) for p in plans])
        return hashlib.sha256(str(value).encode()).hexdigest()

    @staticmethod
    async def row(session, tenant_id, transit_id, lock=False):
        query = select(InTransitStockModel).where(InTransitStockModel.tenant_id==tenant_id,
                                                InTransitStockModel.id==transit_id)
        if lock:
            query = query.with_for_update()
        row = await session.scalar(query)
        if row is None:
            raise CustomException(msg='采购待到记录不存在', status_code=404)
        return row

    @classmethod
    async def detail(cls, session, tenant_id, transit_id):
        row = await cls.row(session, tenant_id, transit_id)
        plans = (await cls.plans(session, tenant_id, [row.id])).get(row.id, [])
        batches, stale = cls.split(row, plans)
        # Receipt totals must be matched by both source request and material, never by header alone.
        receipts = (await session.execute(text("""
            SELECT h.code AS receipt_no,h.in_time AS received_at,
                   sum(coalesce(d.inqty,d.qty,0)) AS quantity
            FROM stg.stg_raw_srm_wms_yarnin h
            JOIN stg.stg_raw_srm_wms_yarnindtl d ON d.mid::text=h.id::text
            JOIN public.xinlan_material m ON m.tenant_id=:tenant AND m.id=:material
             AND upper(trim(d.yarnstyle))=m.material_code
            WHERE upper(trim(h.requist_no))=upper(:request)
            GROUP BY h.code,h.in_time ORDER BY h.in_time,h.code
        """), dict(tenant=tenant_id,material=row.material_id,
                    request=row.shipment_no.rsplit('-',1)[0]))).mappings().all()
        return dict(id=row.id,po=row.purchase_order_no,qty=row.quantity,
            received=row.actual_received_qty or Decimal(0),
            remaining=max(Decimal(0),row.quantity-(row.actual_received_qty or Decimal(0))),
            batches=batches,plansStale=stale,arrivalConfirmed=cls.confirmed(row, plans),revision=cls.revision(row,plans),
            receipts=[dict(r) for r in receipts],orderNo=row.order_no)

    @classmethod
    async def save(cls, session, tenant_id, transit_id, data):
        row = await cls.row(session,tenant_id,transit_id,lock=True)
        plans = (await cls.plans(session,tenant_id,[row.id])).get(row.id,[])
        if data.revision != cls.revision(row,plans):
            raise CustomException(msg='采购数据已变化，请重新读取后保存',status_code=409)
        if str(row.status).upper() in {'CANCELLED','CANCELED','RECEIVED','COMPLETED'} or (row.actual_received_qty or 0)>=row.quantity:
            raise CustomException(msg='已完成或取消的采购不能修改到货计划',status_code=400)
        if sum((p.quantity for p in data.batches),Decimal(0)) != row.quantity:
            raise CustomException(msg='分批计划数量合计必须等于采购数量',status_code=400)
        await session.execute(text('DELETE FROM public.xinlan_purchase_arrival_plan WHERE tenant_id=:tenant AND shipment_no=:shipment AND material_id=:material AND purchase_order_no=:po'),dict(tenant=tenant_id,shipment=row.shipment_no,material=row.material_id,po=row.purchase_order_no))
        for p in sorted(data.batches,key=lambda p:p.expected_date):
            await session.execute(text("""INSERT INTO public.xinlan_purchase_arrival_plan
                (tenant_id,shipment_no,purchase_order_no,material_id,planned_arrival_at,
                 planned_qty,actual_received_qty,status,source_system,created_time,updated_time)
                VALUES (:tenant,:shipment,:po,:material,:eta,:qty,0,'PLANNED','APS',now(),now())"""),
                dict(tenant=tenant_id,shipment=row.shipment_no,po=row.purchase_order_no,material=row.material_id,eta=datetime.combine(p.expected_date,datetime.min.time(),tzinfo=LOCAL_TZ),qty=p.quantity))
        row.version=(row.version or 0)+1
        row.updated_time=datetime.now(timezone.utc)
        await session.flush()
        return await cls.detail(session,tenant_id,transit_id)
