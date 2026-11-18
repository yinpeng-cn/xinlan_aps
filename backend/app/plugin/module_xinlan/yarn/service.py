import asyncio
import copy
import time
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.utils.system_param_util import get_json_param

from .arrivals import PurchaseArrivals
from .crud import YarnCRUD
from .erp_purchase_links import load_erp_purchase_links
from .policy import InventoryPolicy
from .model import YarnDashboardCacheModel
from .schema import (
    LeftoverYarnOutSchema,
    PurchasePlanOutSchema,
    PurchasePlanUpdateSchema,
    PurchasePlanUpsertSchema,
    PurchaseReceiptCreateSchema,
    YarnDashboardOutSchema,
    YarnInventoryOutSchema,
    YarnTransitOutSchema,
)


class YarnService:
    _DASHBOARD_CACHE: dict[str, tuple[float, dict]] = {}
    _DASHBOARD_CACHE_TTL = 10.0
    _DASHBOARD_DB_CACHE_TTL = 300
    _DASHBOARD_CACHE_LOCK = asyncio.Lock()
    """纱线管理业务层：把数据库字段整理成原前端页面能直接使用的数据。"""

    # 协议 §14.1：安全库存＝日均需求量×安全天数×风险修正系数。
    # 两个系数取系统设置「资源与预警 → 纱线安全库存」，下面是参数缺失时的默认值。
    SAFETY_DAYS = Decimal("3")
    SAFETY_RISK_FACTOR = Decimal("1")
    DEMAND_BASE_DAYS = 30
    # 页面窗口按北京日历起算：164 的操作系统时钟是 UTC，不能用进程本地日期。
    LOCAL_TZ = timezone(timedelta(hours=8))

    @staticmethod
    def _param_number(value: object, fallback: Decimal) -> Decimal:
        try:
            number = Decimal(str(value))
        except (ArithmeticError, TypeError, ValueError):
            return fallback
        return number if number >= 0 else fallback

    @classmethod
    async def safety_rules(cls, session: AsyncSession, tenant_id: str) -> tuple[Decimal, Decimal]:
        """读取系统设置里的纱线安全天数与风险修正系数。"""
        resource_rules = (await get_json_param("xinlan_operational_rules", session, tenant_id=tenant_id)).get(
            "resource"
        ) or {}
        return (
            cls._param_number(resource_rules.get("yarn_safety_days"), cls.SAFETY_DAYS),
            cls._param_number(resource_rules.get("yarn_risk_factor"), cls.SAFETY_RISK_FACTOR),
        )

    @classmethod
    async def leftover_usable(cls, session: AsyncSession, tenant_id: str) -> bool:
        """读取「筒脚料可用性」开关；历史配置没有该字段时默认启用。"""
        resource_rules = (
            await get_json_param("xinlan_operational_rules", session, tenant_id=tenant_id)
        ).get("resource") or {}
        value = resource_rules.get("leftover_usable", True)
        if isinstance(value, str):
            return value.strip().lower() not in {"0", "false", "no", "off", "禁用", "停用"}
        return bool(value)

    @classmethod
    async def purchase_inbound_usable(cls, session: AsyncSession, tenant_id: str) -> bool:
        """读取采购计划到货供应保障开关；历史配置没有该字段时默认启用。"""
        resource_rules = (
            await get_json_param("xinlan_operational_rules", session, tenant_id=tenant_id)
        ).get("resource") or {}
        value = resource_rules.get("purchase_inbound_usable", True)
        if isinstance(value, str):
            return value.strip().lower() not in {"0", "false", "no", "off", "禁用", "停用"}
        return bool(value)

    @staticmethod
    def _date(value) -> str:
        return value.date().isoformat() if value else datetime.now(timezone.utc).date().isoformat()

    @classmethod
    def today(cls) -> date:
        return datetime.now(cls.LOCAL_TZ).date()

    @classmethod
    def _use_date(cls, item: dict) -> date:
        """预占的计划用料日。已过期的预占仍占着现货，从今天起算，不能掉出窗口。"""
        planned = item.get("planned_use_at")
        if planned is None:
            return cls.today()
        if planned.tzinfo is None:
            planned = planned.replace(tzinfo=cls.LOCAL_TZ)
        return max(planned.astimezone(cls.LOCAL_TZ).date(), cls.today())

    @classmethod
    def _reserved_within(cls, reservations: list[dict], days: int) -> Decimal:
        """协议 §14.1 的「毛需求」＝排产预占中计划用料日落在未来 ``days`` 天内的量。

        已被 WMS-PICKED 实物消化的部分不再计入：账面库存已经排除了领料批次，
        预占若仍按毛需求扣会形成同量双扣。
        """
        start = cls.today()
        return sum(
            (
                Decimal(str(item.get("open_reserved_qty", item.get("reserved_qty")) or 0))
                for item in reservations
                if (cls._use_date(item) - start).days < days
            ),
            Decimal("0"),
        )

    @staticmethod
    def _front_yarn_type(material_code: str) -> str:
        """用途按纱线编码前缀判定：01 = 经纱，02 = 纬纱，其余归经纬通用。"""
        code = (material_code or "").upper()
        if code.startswith("01"):
            return "warp"
        if code.startswith("02"):
            return "weft"
        return "both"

    @classmethod
    def _reservation_out(cls, reservation: dict) -> dict:
        """把数据库预占记录转换成原前端直接可渲染的订单对象。"""
        return {
            "orderNo": reservation.get("production_order_no", ""),
            "product": reservation.get("product_name", "原纱"),
            "use": reservation.get("yarn_usage", "经纬纱"),
            "qty": reservation.get("reserved_qty", 0),
            "openQty": reservation.get("open_reserved_qty", reservation.get("reserved_qty", 0)),
            "pickedQty": reservation.get("picked_offset_qty", 0),
            "status": "正式排产" if reservation.get("plan_status") == "CONFIRMED" else "待排产",
            "plannedUseDate": cls._use_date(reservation).isoformat(),
            "planConfirmed": reservation.get("plan_status") == "CONFIRMED",
            "phase": "confirmed" if reservation.get("plan_status") == "CONFIRMED" else "pending",
        }

    @staticmethod
    def _history_series(value) -> list[Decimal] | None:
        """ERP 把纱支、供应商、产地等属性写进了 daily_history，前端只认数值数组。

        该列本应是每日用纱量的数值序列，遇到非数值内容一律判定为无效，交由调用方
        回退到按日均推算的序列，避免整个纱线大屏因为一条脏数据返回 400。
        """
        if isinstance(value, dict):
            value = value.get("usage_history")
        if not isinstance(value, list) or not value:
            return None
        series: list[Decimal] = []
        for item in value:
            if isinstance(item, bool) or not isinstance(item, (int, float, str, Decimal)):
                return None
            try:
                series.append(Decimal(str(item)))
            except (ArithmeticError, ValueError):
                return None
        return series

    @staticmethod
    def _supplier_name(profile) -> str | None:
        attributes = profile.daily_history if profile and isinstance(profile.daily_history, dict) else {}
        value = attributes.get("supplier")
        if not isinstance(value, str):
            return None
        value = value.strip()
        return value if value and value.lower() not in {"null", "none", "undefined"} else None

    @staticmethod
    def _inventory_summary(materials: list[dict]) -> dict[str, dict[str, Decimal | int]]:
        """按库存预警页同一公式汇总各预测窗口的紧缺项和净缺口。

        这里不读取采购需求或订单行的第二套口径，只使用 inventory_list 已经整理好的
        预占、合格库存、筒脚料、已领料、安全库存和有效采购待到字段。
        """
        result: dict[str, dict[str, Decimal | int]] = {}
        for horizon in (7, 14, 30):
            demand_key = f"demand{horizon}"
            supply_key = f"purchaseSupply{horizon}"
            shortage_count = 0
            total_gap = Decimal("0")
            for row in materials:
                demand = Decimal(str(row.get(demand_key) or 0))
                safety = Decimal(str(row.get("safety") or 0))
                stock = Decimal(str(row.get("stock") or 0))
                leftover = Decimal(str(row.get("leftover") or 0))
                picked = Decimal(str(row.get("pickedTotal") or 0))
                inbound = Decimal(str(row.get(supply_key) or 0))
                gap = max(Decimal("0"), demand + safety - stock - leftover - picked - inbound)
                if gap > 0:
                    shortage_count += 1
                    total_gap += gap
            result[str(horizon)] = {
                "horizon": horizon,
                "shortage_count": shortage_count,
                "total_net_gap": total_gap,
            }
        return result

    @classmethod
    async def inventory_list(cls, session: AsyncSession, tenant_id: str, keyword: str | None = None) -> list[dict]:
        materials = await YarnCRUD.get_yarn_materials(session, tenant_id, keyword)
        profiles = await YarnCRUD.material_profiles(session, tenant_id)
        policies = await InventoryPolicy.load(session, tenant_id)
        suggestions = await YarnCRUD.supplier_suggestions(session, tenant_id)
        # 预占口径与联动排产总览一致：已拆合缸建链的批次（含未正式排产的试排链路）
        # 都按毛需求占住现货；历史演示台账和采购需求不扣减现货。
        reservations = await YarnCRUD.scheme_reservations_by_material(session, tenant_id)
        stock_balances = await YarnCRUD.stock_balances(session, tenant_id)
        leftover_sums = await YarnCRUD.leftover_sums(session, tenant_id)
        if not await cls.leftover_usable(session, tenant_id):
            leftover_sums = {}
        demand_sums = await YarnCRUD.purchase_demand_sums(session, tenant_id)
        if not await cls.purchase_inbound_usable(session, tenant_id):
            demand_sums = {}
        safety_days, risk_factor = await cls.safety_rules(session, tenant_id)
        zero = Decimal("0")
        rows: list[dict] = []
        for material in materials:
            balance = stock_balances.get(material.id)
            stock = Decimal(balance['book'] or 0) if balance else zero
            usable_stock = Decimal(balance['usable'] or 0) if balance else zero
            leftover = leftover_sums.get(material.id, zero)
            supply7, supply14, supply30 = demand_sums.get(material.id, (zero, zero, zero))
            # 日均需求量与毛需求同源（协议 §14.1）：取排产预占的 30 天窗口，不取采购需求表。
            material_reservations = reservations.get(material.id, [])
            picked_total = sum(
                (Decimal(str(item.get("picked_offset_qty") or 0)) for item in material_reservations),
                zero,
            )
            demand7, demand14, demand30 = (cls._reserved_within(material_reservations, h) for h in (7, 14, 30))
            daily = cls._reserved_within(material_reservations, cls.DEMAND_BASE_DAYS) / Decimal(
                cls.DEMAND_BASE_DAYS
            )
            profile = profiles.get(material.id)
            # 档案里人工维护的安全库存优先；无档案时按 §14.1 公式计算，不再兜底成固定 100 kg。
            policy = policies.get(material.id, {})
            if policy.get('safety_stock') is not None:
                safety = policy['safety_stock']
            else:
                safety = daily * safety_days * risk_factor
            # ERP 档案属性由同步流程保存在 daily_history 对象中；数值历史数组不含厂家。
            supplier = cls._supplier_name(profile)
            name = (material.material_name or '').strip()
            name_missing = not name or name == material.material_code
            spec = (material.specification or '').strip()
            if name_missing and spec and spec.replace('.', '', 1).isdigit():
                spec = f'原始规格 {spec}（待核对）'
            row = YarnInventoryOutSchema(
                material_id=material.id,
                code=material.material_code,
                name='品名待补' if name_missing else name,
                spec=spec or '规格待补',
                type=cls._front_yarn_type(material.material_code),
                supplier=supplier,
                supplierSuggestions=suggestions.get(material.id, []),
                stock=stock,
                usableStock=usable_stock,
                stockRecorded=balance is not None,
                returnedStock=Decimal(balance['returned'] or 0) if balance else zero,
                unavailableStock=max(zero, stock - usable_stock),
                materialInfoComplete=not name_missing and bool(spec),
                reserved=demand7,
                demand7=demand7,
                demand14=demand14,
                demand30=demand30,
                pickedTotal=picked_total,
                purchaseSupply7=supply7,
                purchaseSupply14=supply14,
                purchaseSupply30=supply30,
                safety=safety,
                daily=daily,
                leftover=leftover,
                lead=policy.get('purchase_lead_days', 7),
                policyVersion=policy.get('version', 0),
                safetyOverride=policy.get('safety_stock'),
                policyLogs=policy.get('change_logs', []),
                update=cls._date(material.updated_time or material.created_time),
                orders=[cls._reservation_out(item) for item in material_reservations],
                history=cls._history_series(profile.daily_history if profile else None) or [],
            )
            rows.append(row.model_dump(mode="json"))
        return rows

    @classmethod
    async def transit_list(cls, session: AsyncSession, tenant_id: str, status: str | None = None) -> list[dict]:
        rows = await YarnCRUD.transit_list(session, tenant_id)
        plans_by_id = await PurchaseArrivals.plans(session, tenant_id, [r.id for r, _ in rows])
        result: list[dict] = []
        today = datetime.now(cls.LOCAL_TZ).date().isoformat()
        for transit, material in rows:
            source_status = (transit.status or '').upper()
            if source_status in {'CANCELLED', 'CANCELED', '已取消'}:
                continue
            batches, stale = PurchaseArrivals.split(transit, plans_by_id.get(transit.id, []))
            arrival_confirmed = PurchaseArrivals.confirmed(transit, plans_by_id.get(transit.id, []))
            received = transit.actual_received_qty or Decimal(0)
            pending = max(Decimal(0), transit.quantity - received)
            late = pending > 0 and (source_status == 'DELAYED' or (
                arrival_confirmed and any(b['remaining'] > 0 and b['eta'] < today for b in batches)
            ))
            front_status = 'received' if pending == 0 else 'partial' if received > 0 else 'shipping'
            filter_status = (status or '').lower()
            if (filter_status == 'delayed' and not late) or (
                filter_status not in {'', 'delayed', front_status, source_status.lower()}
            ):
                continue
            eta = next((b['eta'] for b in batches if b['remaining'] > 0), batches[-1]['eta'])
            result.append(
                YarnTransitOutSchema(
                    id=transit.id,
                    po=transit.purchase_order_no,
                    line=None,
                    code=material.material_code,
                    supplier=transit.supplier_code,
                    qty=transit.quantity,
                    remaining=pending,
                    received=transit.actual_received_qty or Decimal("0"),
                    eta=eta if arrival_confirmed else None,
                    latestDate=batches[-1]['eta'] if arrival_confirmed else None,
                    status=front_status,
                    delayed=late,
                    orderNo=transit.order_no,
                    supplyScope='order' if transit.order_no else 'general',
                    batches=batches, plansStale=stale, arrivalConfirmed=arrival_confirmed,
                ).model_dump(mode="json")
            )
        return result

    @classmethod
    async def leftover_list(cls, session: AsyncSession, tenant_id: str) -> list[dict]:
        rows = await YarnCRUD.leftover_list(session, tenant_id)
        usable = await cls.leftover_usable(session, tenant_id)
        return [
            LeftoverYarnOutSchema(
                id=leftover.id,
                no=leftover.leftover_lot_no,
                code=material.material_code,
                qty=leftover.quantity,
                available=(
                    leftover.quantity
                    if usable and leftover.status == 'AVAILABLE' and (leftover.quality_level or '').upper() in {"A", "QUALIFIED", "合格"}
                    else Decimal("0")
                ),
                result={"A": "合格", "QUALIFIED": "合格", "PENDING": "待检", "UNQUALIFIED": "不合格"}.get((leftover.quality_level or "").upper(), leftover.quality_level or "待检"),
                snapshotAt=cls._date(leftover.snapshot_at) if leftover.snapshot_at else None,
                order=leftover.source_order_no,
            ).model_dump(mode="json")
            for leftover, material in rows
        ]

    @classmethod
    async def purchase_plan_list(cls, session: AsyncSession, tenant_id: str) -> list[dict]:
        rows = await YarnCRUD.purchase_plan_list(session, tenant_id)
        receipts = await YarnCRUD.purchase_receipts(session, tenant_id)
        erp_links = await load_erp_purchase_links(session, tenant_id, [p.requirement_no for p, _ in rows])
        suggestions = await YarnCRUD.supplier_suggestions(session, tenant_id)
        result: list[dict] = []
        for plan, material in rows:
            status = YarnCRUD.to_front_status(plan.status)
            batches = sorted(plan.delivery_schedules or [], key=lambda item: (item["date"], item["id"]))
            outstanding = [item for item in batches if Decimal(str(item["qty"])) > Decimal(str(item.get("received_qty", 0)))]
            if status == "ordered" and outstanding and date.fromisoformat(outstanding[0]["date"]) < cls.today():
                status = "overdue"
            qty = plan.suggested_purchase_qty or Decimal("0")
            unit_price = plan.unit_price
            result.append(
                PurchasePlanOutSchema(
                    id=plan.id,
                    planNo=plan.requirement_no,
                    purchaseOrderNo=plan.purchase_order_no,
                    documentDate=plan.document_date.isoformat() if plan.document_date else None,
                    generatedAt=plan.created_time.isoformat() if plan.created_time else None,
                    operator=(plan.change_logs or [{}])[0].get("operator"),
                    changeLogs=plan.change_logs or [],
                    version=plan.version,
                    code=material.material_code,
                    name=material.material_name,
                    spec=material.specification,
                    type=cls._front_yarn_type(material.material_code),
                    source=plan.source,
                    horizon=plan.horizon,
                    demand=plan.gross_required_qty,
                    gap=plan.shortage_qty,
                    qty=qty,
                    received=plan.received_qty or Decimal("0"),
                    supplier=plan.supplier_code,
                    supplierSuggestions=suggestions.get(material.id, []),
                    deliverySchedules=batches,
                    receipts=receipts.get(plan.requirement_no, []),
                    unitPrice=unit_price,
                    amount=qty * unit_price if unit_price is not None else None,
                    expectedDate=batches[0]["date"] if batches else None,
                    latestDate=cls._date(plan.required_at) if plan.required_at else None,
                    orderDate=plan.document_date.isoformat() if plan.document_date else None,
                    status=status,
                    urgency=plan.urgency,
                    remark=plan.remark,
                ).model_dump(mode="json")
            )
        # ERP links are a projection of existing staging records, never inventory movements.
        for output in result:
            info = erp_links.get(output["planNo"])
            if not info or any(d["material_code"] != output["code"].strip().upper() for d in info["sourceDetails"]):
                continue
            info = dict(info)
            source_name, source_spec = info.pop("name"), info.pop("spec")
            output.update(PurchasePlanOutSchema(**{**output, **info}).model_dump(mode="json"))
            if not output.get("name"):
                output["name"] = source_name
            if not output.get("spec"):
                output["spec"] = source_spec
        return result

    @classmethod
    async def dashboard(cls, session: AsyncSession, tenant_id: str, *, force: bool = False) -> dict:
        now = time.monotonic()
        cached = cls._DASHBOARD_CACHE.get(str(tenant_id))
        if not force and cached and now - cached[0] < cls._DASHBOARD_CACHE_TTL:
            return copy.deepcopy(cached[1])

        # 多个页面同时初始化时只允许一个请求执行全量纱线汇总，
        # 其他请求等待后直接复用结果，避免 dashboard 重复占满数据库连接。
        async with cls._DASHBOARD_CACHE_LOCK:
            now = time.monotonic()
            cached = cls._DASHBOARD_CACHE.get(str(tenant_id))
            if not force and cached and now - cached[0] < cls._DASHBOARD_CACHE_TTL:
                return copy.deepcopy(cached[1])

            db_cached = await session.scalar(select(YarnDashboardCacheModel).where(
                YarnDashboardCacheModel.tenant_id == tenant_id,
                YarnDashboardCacheModel.refreshed_at >= datetime.now(timezone.utc)
                - timedelta(seconds=cls._DASHBOARD_DB_CACHE_TTL),
            ))
            if db_cached and not force:
                data = copy.deepcopy(db_cached.payload)
                cls._DASHBOARD_CACHE[str(tenant_id)] = (time.monotonic(), data)
                return data
            data = await cls._dashboard_uncached(session, tenant_id)
            db_cached = await session.scalar(select(YarnDashboardCacheModel).where(
                YarnDashboardCacheModel.tenant_id == tenant_id,
            ))
            if db_cached:
                db_cached.payload = data
                db_cached.refreshed_at = datetime.now(timezone.utc)
                db_cached.version = int(db_cached.version or 0) + 1
            else:
                session.add(YarnDashboardCacheModel(
                    tenant_id=tenant_id,
                    payload=data,
                    refreshed_at=datetime.now(timezone.utc),
                ))
            cls._DASHBOARD_CACHE[str(tenant_id)] = (time.monotonic(), data)
            return copy.deepcopy(data)

    @classmethod
    async def _dashboard_uncached(cls, session: AsyncSession, tenant_id: str) -> dict:
        materials = await cls.inventory_list(session, tenant_id)
        data = YarnDashboardOutSchema(
            materials=materials,
            transits=await cls.transit_list(session, tenant_id),
            leftovers=await cls.leftover_list(session, tenant_id),
            purchasePlans=await cls.purchase_plan_list(session, tenant_id),
            summary=cls._inventory_summary(materials),
        )
        return data.model_dump(mode="json")

    @classmethod
    def invalidate_dashboard_cache(cls, tenant_id: str) -> None:
        cls._DASHBOARD_CACHE.pop(str(tenant_id), None)

    @classmethod
    async def sync_service(cls, session: AsyncSession, tenant_id: str, scope: str) -> dict:
        # 目前公司 ERP/WMS/SCM 未接入，这里先从 PostgreSQL 重新取数。
        cls.invalidate_dashboard_cache(tenant_id)
        dashboard = await cls.dashboard(session, tenant_id, force=True)
        return {
            "scope": scope,
            "source": "PostgreSQL",
            "material_count": len(dashboard["materials"]),
            "transit_count": len(dashboard["transits"]),
            "leftover_count": len(dashboard["leftovers"]),
            "purchase_plan_count": len(dashboard["purchasePlans"]),
            "sync_time": datetime.now(timezone.utc),
            "status": "SUCCESS",
        }

    @classmethod
    async def upsert_purchase_plan(cls, session: AsyncSession, tenant_id: str, data: PurchasePlanUpsertSchema, actor: dict) -> dict:
        row = await YarnCRUD.upsert_purchase_plan(session, tenant_id, data, actor)
        # 写入后重新按列表格式返回，避免前端拿到半成品字段。
        plans = await cls.purchase_plan_list(session, tenant_id)
        return next((plan for plan in plans if plan["planNo"] == row.requirement_no), {})

    @classmethod
    async def update_purchase_plan(
        cls,
        session: AsyncSession,
        tenant_id: str,
        plan_no: str,
        data: PurchasePlanUpdateSchema,
        actor: dict,
    ) -> dict | None:
        row = await YarnCRUD.update_purchase_plan(session, tenant_id, plan_no, data, actor)
        if row is None:
            return None
        plans = await cls.purchase_plan_list(session, tenant_id)
        return next((plan for plan in plans if plan["planNo"] == plan_no), None)

    @classmethod
    async def receive_purchase_plan(
        cls,
        session: AsyncSession,
        tenant_id: str,
        plan_no: str,
        data: PurchaseReceiptCreateSchema,
        actor: dict,
    ) -> dict | None:
        """把一次到货同时写入采购计划和库存批次。"""
        plan = await YarnCRUD.receipt_purchase_plan(
            session,
            tenant_id,
            plan_no,
            data.quantity,
            data.warehouse_code,
            data.location_code,
            data.request_id,
            actor,
            data.receipt_no,
            data.received_at,
            data.schedule_id,
            data.quality_status,
            data.lot_no,
        )
        if plan is None:
            return None
        row, receipt, replayed = plan
        plans = await cls.purchase_plan_list(session, tenant_id)
        front_plan = next((item for item in plans if item["planNo"] == plan_no), None)
        return {"plan": front_plan, "receivedQty": receipt.quantity, "received_qty": receipt.quantity,
                "requestId": receipt.request_id, "lotNo": receipt.lot_no, "replayed": replayed,
                "receiptNo": receipt.receipt_no, "receivedAt": receipt.received_at.isoformat(),
                "scheduleId": receipt.schedule_id, "actualLotNo": receipt.actual_lot_no,
                "qualityStatus": receipt.quality_status}
