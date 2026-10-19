from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.utils.system_param_util import get_json_param

from .crud import YarnCRUD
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
        """协议 §14.1 的「毛需求」＝排产预占中计划用料日落在未来 ``days`` 天内的量。"""
        start = cls.today()
        return sum(
            (
                Decimal(str(item.get("reserved_qty") or 0))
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
            "status": "正式排产" if reservation.get("plan_status") == "CONFIRMED" else "待排产",
            "plannedUseDate": cls._use_date(reservation).isoformat(),
        }

    @staticmethod
    def _daily_history(daily: Decimal) -> list[Decimal]:
        base = max(Decimal("1"), daily)
        return [round(base * Decimal(str(rate)), 1) for rate in [0.8, 0.9, 1, 1.1, 0.95, 1.05, 1.15]]

    @staticmethod
    def _history_series(value) -> list[Decimal] | None:
        """ERP 把纱支、供应商、产地等属性写进了 daily_history，前端只认数值数组。

        该列本应是每日用纱量的数值序列，遇到非数值内容一律判定为无效，交由调用方
        回退到按日均推算的序列，避免整个纱线大屏因为一条脏数据返回 400。
        """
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

    @classmethod
    async def inventory_list(cls, session: AsyncSession, tenant_id: str, keyword: str | None = None) -> list[dict]:
        materials = await YarnCRUD.get_yarn_materials(session, tenant_id, keyword)
        profiles = await YarnCRUD.material_profiles(session, tenant_id)
        # 预占口径与联动排产总览一致：已拆合缸建链的批次（含未正式排产的试排链路）
        # 都按毛需求占住现货；历史演示台账和采购需求不扣减现货。
        reservations = await YarnCRUD.scheme_reservations_by_material(session, tenant_id)
        stock_sums = await YarnCRUD.stock_sums(session, tenant_id)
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
            stock = stock_sums.get(material.id, zero)
            leftover = leftover_sums.get(material.id, zero)
            demand7, demand14, demand30 = demand_sums.get(material.id, (zero, zero, zero))
            # 日均需求量与毛需求同源（协议 §14.1）：取排产预占的 30 天窗口，不取采购需求表。
            material_reservations = reservations.get(material.id, [])
            daily = cls._reserved_within(material_reservations, cls.DEMAND_BASE_DAYS) / Decimal(
                cls.DEMAND_BASE_DAYS
            )
            profile = profiles.get(material.id)
            # 档案里人工维护的安全库存优先；无档案时按 §14.1 公式计算，不再兜底成固定 100 kg。
            if profile is not None and profile.safety_stock > 0:
                safety = profile.safety_stock
            else:
                safety = daily * safety_days * risk_factor
            supplier = material.source_system or "未维护供应商"
            row = YarnInventoryOutSchema(
                material_id=material.id,
                code=material.material_code,
                name=material.material_name,
                spec=material.specification,
                type=cls._front_yarn_type(material.material_code),
                supplier=supplier,
                stock=stock,
                reserved=demand7,
                demand7=demand7,
                demand14=demand14,
                demand30=demand30,
                safety=safety,
                daily=daily,
                leftover=leftover,
                lead=7,
                update=cls._date(material.updated_time or material.created_time),
                orders=[cls._reservation_out(item) for item in material_reservations],
                history=cls._history_series(profile.daily_history if profile else None) or cls._daily_history(daily),
            )
            rows.append(row.model_dump(mode="json"))
        return rows

    @classmethod
    async def transit_list(cls, session: AsyncSession, tenant_id: str, status: str | None = None) -> list[dict]:
        rows = await YarnCRUD.transit_list(session, tenant_id, status)
        result: list[dict] = []
        for transit, material in rows:
            status_map = {"SHIPPED": "shipping", "PART_RECEIVED": "shipping", "RECEIVED": "received", "DELAYED": "delayed"}
            front_status = status_map.get((transit.status or "").upper(), "shipping")
            result.append(
                YarnTransitOutSchema(
                    id=transit.id,
                    po=transit.purchase_order_no,
                    line=str(transit.id).zfill(2),
                    code=material.material_code,
                    supplier=transit.supplier_code or material.source_system,
                    qty=transit.quantity,
                    received=transit.actual_received_qty or Decimal("0"),
                    eta=cls._date(transit.expected_arrival_at),
                    latestDate=cls._date(transit.expected_arrival_at),
                    status=front_status,
                    orderNo=transit.order_no,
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
                    if usable and (leftover.quality_level or "A").upper() in {"A", "QUALIFIED", "合格"}
                    else Decimal("0")
                ),
                result="合格" if (leftover.quality_level or "A").upper() in {"A", "QUALIFIED", "合格"} else leftover.quality_level or "待检",
                snapshotAt=cls._date(leftover.snapshot_at),
                order=None,
            ).model_dump(mode="json")
            for leftover, material in rows
        ]

    @classmethod
    async def purchase_plan_list(cls, session: AsyncSession, tenant_id: str) -> list[dict]:
        rows = await YarnCRUD.purchase_plan_list(session, tenant_id)
        result: list[dict] = []
        for plan, material in rows:
            status = YarnCRUD.to_front_status(plan.status)
            # 已发采购单且要求到货日已过，前端需要明确显示为逾期，
            # 不能继续把它伪装成普通“采购中”。
            if status == "ordered" and plan.required_at and plan.required_at < datetime.now(timezone.utc):
                status = "overdue"
            qty = plan.suggested_purchase_qty or Decimal("0")
            unit_price = Decimal("20")
            result.append(
                PurchasePlanOutSchema(
                    id=plan.id,
                    planNo=plan.requirement_no,
                    purchaseOrderNo=f"PO{plan.requirement_no[-8:]}" if status in {"ordered", "partial", "received"} else "",
                    documentDate=cls._date(plan.suggested_order_at) if status in {"ordered", "partial", "received"} else "",
                    generatedAt=cls._date(plan.suggested_order_at),
                    code=material.material_code,
                    name=material.material_name,
                    spec=material.specification,
                    type=cls._front_yarn_type(material.material_code),
                    source="后端采购需求",
                    horizon=14,
                    demand=plan.gross_required_qty,
                    gap=plan.shortage_qty,
                    qty=qty,
                    received=plan.received_qty or Decimal("0"),
                    supplier=material.source_system or "未维护供应商",
                    unitPrice=unit_price,
                    amount=qty * unit_price,
                    expectedDate=cls._date(plan.required_at),
                    latestDate=cls._date(plan.required_at),
                    orderDate=cls._date(plan.suggested_order_at),
                    status=status,
                    urgency="urgent" if plan.shortage_qty > 0 else "normal",
                    remark="由库存缺口和采购需求表生成",
                ).model_dump(mode="json")
            )
        return result

    @classmethod
    async def dashboard(cls, session: AsyncSession, tenant_id: str) -> dict:
        data = YarnDashboardOutSchema(
            materials=await cls.inventory_list(session, tenant_id),
            transits=await cls.transit_list(session, tenant_id),
            leftovers=await cls.leftover_list(session, tenant_id),
            purchasePlans=await cls.purchase_plan_list(session, tenant_id),
        )
        return data.model_dump(mode="json")

    @classmethod
    async def sync_service(cls, session: AsyncSession, tenant_id: str, scope: str) -> dict:
        # 目前公司 ERP/WMS/SCM 未接入，这里先从 PostgreSQL 重新取数。
        dashboard = await cls.dashboard(session, tenant_id)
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
    async def upsert_purchase_plan(cls, session: AsyncSession, tenant_id: str, data: PurchasePlanUpsertSchema) -> dict:
        row = await YarnCRUD.upsert_purchase_plan(session, tenant_id, data)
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
    ) -> dict | None:
        row = await YarnCRUD.update_purchase_plan(session, tenant_id, plan_no, data)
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
    ) -> dict | None:
        """把一次到货同时写入采购计划和库存批次。"""
        plan = await YarnCRUD.receipt_purchase_plan(
            session,
            tenant_id,
            plan_no,
            data.quantity,
            data.warehouse_code,
            data.location_code,
        )
        if plan is None:
            return None
        plans = await cls.purchase_plan_list(session, tenant_id)
        front_plan = next((item for item in plans if item["planNo"] == plan_no), None)
        return {"plan": front_plan, "received_qty": data.quantity}
