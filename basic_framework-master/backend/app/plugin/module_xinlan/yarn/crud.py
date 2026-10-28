from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import case, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.tenant.model import TenantModel
from app.core.exceptions import CustomException

from .model import (
    InTransitStockModel,
    InventoryLotModel,
    LeftoverYarnLotModel,
    MaterialModel,
    PurchaseRequirementModel,
    YarnMaterialProfileModel,
    YarnReservationModel,
)
from .schema import PurchasePlanUpdateSchema, PurchasePlanUpsertSchema


def _reservation_sort_key(item: dict):
    planned = item.get("planned_use_at")
    return (planned is None, planned or datetime.max.replace(tzinfo=timezone.utc))


class YarnCRUD:
    """纱线管理的数据访问层，只负责查表和写表。"""

    @staticmethod
    async def tenant_name(session: AsyncSession, tenant_id: str) -> str:
        try:
            tenant_pk = int(tenant_id)
        except (TypeError, ValueError) as exc:
            raise CustomException(msg="租户编号无效", status_code=400) from exc
        name = await session.scalar(select(TenantModel.name).where(TenantModel.id == tenant_pk))
        if not name:
            raise CustomException(msg="当前租户不存在", status_code=400)
        return name

    @staticmethod
    async def get_yarn_materials(
        session: AsyncSession,
        tenant_id: str,
        keyword: str | None = None,
    ) -> Sequence[MaterialModel]:
        statement = select(MaterialModel).where(
            MaterialModel.tenant_id == tenant_id,
            MaterialModel.material_type == "YARN",
        )
        if keyword:
            word = f"%{keyword.strip()}%"
            statement = statement.where(
                or_(
                    MaterialModel.material_code.ilike(word),
                    MaterialModel.material_name.ilike(word),
                    MaterialModel.specification.ilike(word),
                )
            )
        statement = statement.order_by(MaterialModel.material_code)
        result = await session.scalars(statement)
        return result.all()

    @staticmethod
    async def material_by_code(
        session: AsyncSession,
        tenant_id: str,
        material_code: str,
    ) -> MaterialModel | None:
        return await session.scalar(
            select(MaterialModel).where(
                MaterialModel.tenant_id == tenant_id,
                MaterialModel.material_code == material_code.strip(),
            )
        )

    @staticmethod
    async def stock_sums(session: AsyncSession, tenant_id: str) -> dict[int, Decimal]:
        statement = (
            select(
                InventoryLotModel.material_id,
                func.coalesce(func.sum(InventoryLotModel.on_hand_qty), 0),
            )
            .where(
                InventoryLotModel.tenant_id == tenant_id,
                InventoryLotModel.status == "AVAILABLE",
                InventoryLotModel.quality_status == "QUALIFIED",
                # “账面库存”严格反映 WMS 入库减出库结存。
                # WMS-PICKED 是已从仓库发出的车间领料量，不属于仓库账面结存，
                # 不能混加到库存预警页的账面库存列。
                or_(
                    InventoryLotModel.source_system.is_(None),
                    InventoryLotModel.source_system != "WMS-PICKED",
                ),
            )
            .group_by(InventoryLotModel.material_id)
        )
        rows = await session.execute(statement)
        return {material_id: Decimal(value or 0) for material_id, value in rows}

    @staticmethod
    async def leftover_sums(session: AsyncSession, tenant_id: str) -> dict[int, Decimal]:
        statement = (
            select(
                LeftoverYarnLotModel.material_id,
                func.coalesce(func.sum(LeftoverYarnLotModel.quantity), 0),
            )
            .where(
                LeftoverYarnLotModel.tenant_id == tenant_id,
                LeftoverYarnLotModel.status == "AVAILABLE",
                or_(
                    LeftoverYarnLotModel.quality_level.is_(None),
                    LeftoverYarnLotModel.quality_level.in_(("QUALIFIED", "合格", "A")),
                ),
            )
            .group_by(LeftoverYarnLotModel.material_id)
        )
        rows = await session.execute(statement)
        return {material_id: Decimal(value or 0) for material_id, value in rows}

    @staticmethod
    async def purchase_demand_sums(
        session: AsyncSession,
        tenant_id: str,
    ) -> dict[int, tuple[Decimal, Decimal, Decimal]]:
        """一次取回 7/14/30 天三档需求，替代逐物料三连查。"""
        now = datetime.now(timezone.utc)
        qty = PurchaseRequirementModel.gross_required_qty
        statement = (
            select(
                PurchaseRequirementModel.material_id,
                *[
                    func.coalesce(
                        func.sum(
                            case(
                                (PurchaseRequirementModel.required_at <= now + timedelta(days=horizon), qty),
                                else_=0,
                            )
                        ),
                        0,
                    )
                    for horizon in (7, 14, 30)
                ],
            )
            .where(
                PurchaseRequirementModel.tenant_id == tenant_id,
                PurchaseRequirementModel.status != "CANCELLED",
            )
            .group_by(PurchaseRequirementModel.material_id)
        )
        rows = await session.execute(statement)
        return {
            material_id: (Decimal(demand7 or 0), Decimal(demand14 or 0), Decimal(demand30 or 0))
            for material_id, demand7, demand14, demand30 in rows
        }

    @staticmethod
    async def material_profiles(session: AsyncSession, tenant_id: str) -> dict[int, YarnMaterialProfileModel]:
        """一次读出页面档案，避免在库存循环中重复查询。"""
        rows = await session.scalars(
            select(YarnMaterialProfileModel).where(YarnMaterialProfileModel.tenant_id == tenant_id)
        )
        return {row.material_id: row for row in rows.all()}

    @staticmethod
    async def reservations_by_material(session: AsyncSession, tenant_id: str) -> dict[int, list[YarnReservationModel]]:
        """按物料分组返回未来排产预占，服务层只负责转换成页面字段。"""
        rows = await session.scalars(
            select(YarnReservationModel)
            .where(YarnReservationModel.tenant_id == tenant_id)
            .order_by(YarnReservationModel.planned_use_at, YarnReservationModel.id)
        )
        result: dict[int, list[YarnReservationModel]] = {}
        for row in rows.all():
            result.setdefault(row.material_id, []).append(row)
        return result

    @staticmethod
    async def scheme_reservations_by_material(
        session: AsyncSession, tenant_id: str
    ) -> dict[int, list[dict]]:
        """按联动排产总览的链路口径计算原纱预占（含未正式排产的试排链路）。

        取数范围与 ``ScheduleService.overview`` 完全一致：只认带
        ``BATCH_SCHEME_CONFIRMED`` 审计（即已完成拆/合缸建链）且未作废的方案，
        同一生产批次只保留一个方案（CONFIRMED 优先，其次方案编号最大），
        因此既不会漏掉待排链路的毛需求，也不会把历史作废方案重复计入。

        ``xinlan_yarn_reservation`` 里既有历史演示数据也有采购台账，不能当预占用；
        本函数只动态计算，不修改 WMS 库存。协议 §7.4 要求待排产阶段就展示需求量，
        所以试排/未排链路的毛需求同样要占住现货，否则其他链路会误判纱线仍可用。
        """
        rows = (
            await session.execute(
                text(
                    """
                    WITH chain_plans AS (
                        SELECT DISTINCT plan_id
                        FROM public.xinlan_schedule_change_audit
                        WHERE tenant_id = :tenant_id
                          AND plan_id IS NOT NULL
                          AND change_type = 'BATCH_SCHEME_CONFIRMED'
                    ), live_plans AS (
                        SELECT p.id AS plan_id, p.status AS plan_status
                        FROM public.xinlan_schedule_plan p
                        JOIN chain_plans cp ON cp.plan_id = p.id
                        WHERE p.tenant_id = :tenant_id
                          AND p.status NOT IN ('CANCELLED', 'CANCELED')
                    ), batch_plan AS (
                        SELECT DISTINCT ON (b.id)
                               b.id AS batch_id, lp.plan_id, lp.plan_status
                        FROM public.xinlan_production_batch b
                        JOIN public.xinlan_schedule_task t
                          ON t.tenant_id = b.tenant_id AND t.batch_id = b.id
                         AND t.status <> 'CANCELLED'
                        JOIN live_plans lp ON lp.plan_id = t.plan_id
                        WHERE b.tenant_id = :tenant_id
                        ORDER BY b.id, (lp.plan_status = 'CONFIRMED') DESC, lp.plan_id DESC
                    ), scheme_batches AS (
                        SELECT b.id AS batch_id,
                               b.quantity AS batch_quantity,
                               bp.plan_status,
                               po.production_order_no,
                               COALESCE(card.production_quantity,
                                        sol.quantity, b.quantity) AS source_quantity,
                               COALESCE(card.warp_yarns::jsonb, '[]'::jsonb) AS warp_yarns,
                               COALESCE(card.weft_yarns::jsonb, '[]'::jsonb) AS weft_yarns,
                               b.selected_yarns::jsonb AS selected_yarns,
                               COALESCE(MIN(t.start_at), now()) AS planned_use_at
                        FROM batch_plan bp
                        JOIN public.xinlan_production_batch b ON b.id = bp.batch_id
                        JOIN public.xinlan_schedule_task t
                          ON t.tenant_id = b.tenant_id AND t.batch_id = b.id
                         AND t.plan_id = bp.plan_id AND t.status <> 'CANCELLED'
                        JOIN public.xinlan_production_order po
                          ON po.tenant_id = b.tenant_id AND po.id = b.production_order_id
                        LEFT JOIN public.xinlan_sales_order_line sol
                          ON sol.tenant_id = po.tenant_id AND sol.id = po.sales_order_line_id
                        LEFT JOIN public.xinlan_sales_order so
                          ON so.tenant_id = sol.tenant_id AND so.id = sol.sales_order_id
                        LEFT JOIN public.xinlan_product p
                          ON p.tenant_id = sol.tenant_id AND p.id = sol.product_id
                        LEFT JOIN LATERAL (
                            SELECT oo.production_quantity, oo.order_product_no,
                                   oo.production_product_no, oo.warp_yarns, oo.weft_yarns
                            FROM public.xinlan_original_order oo
                            WHERE oo.tenant_id = po.tenant_id
                              AND oo.order_no = so.sales_order_no
                              AND (oo.seq_no = sol.line_no OR oo.seq_no IS NULL)
                              AND (
                                  p.product_code IS NULL
                                  OR upper(trim(COALESCE(oo.production_product_no,
                                                          oo.order_product_no)))
                                     = upper(trim(p.product_code))
                              )
                            ORDER BY (oo.seq_no = sol.line_no) DESC NULLS LAST,
                                     oo.seq_no NULLS LAST, oo.id
                            LIMIT 1
                        ) card ON TRUE
                        GROUP BY b.id, b.quantity, bp.plan_status, po.production_order_no,
                                 card.production_quantity, sol.quantity,
                                 card.warp_yarns, card.weft_yarns, b.selected_yarns
                    ), yarn_rows AS (
                        SELECT fb.*, item AS yarn
                        FROM scheme_batches fb
                        CROSS JOIN LATERAL jsonb_array_elements(fb.selected_yarns) item
                        WHERE fb.selected_yarns IS NOT NULL
                        UNION ALL
                        SELECT fb.*, item AS yarn
                        FROM scheme_batches fb
                        CROSS JOIN LATERAL jsonb_array_elements(fb.warp_yarns || fb.weft_yarns) item
                        WHERE fb.selected_yarns IS NULL
                    ), resolved AS (
                        SELECT COALESCE(NULLIF(yarn->>'material_id', '')::bigint, m.id) AS material_id,
                               yr.production_order_no,
                               yr.plan_status,
                               yr.planned_use_at,
                               yarn,
                               yr.batch_quantity,
                               yr.source_quantity,
                               m.material_name
                        FROM yarn_rows yr
                        LEFT JOIN public.xinlan_material m
                          ON m.tenant_id = :tenant_id
                         AND lower(trim(m.material_code)) = lower(trim(COALESCE(
                               yarn->>'material_code', yarn->>'yarn_material_code', yarn->>'yarn_code')))
                    )
                    SELECT material_id,
                           production_order_no,
                           plan_status,
                           COALESCE(material_name, '原纱') AS product_name,
                           COALESCE(yarn->>'role', '经纬纱') AS yarn_usage,
                           SUM(
                               CASE
                                 WHEN NULLIF(yarn->>'usage_kg', '') IS NULL THEN 0
                                 WHEN source_quantity <= 0 THEN 0
                                 ELSE batch_quantity / source_quantity * (yarn->>'usage_kg')::numeric
                               END
                           ) AS reserved_qty,
                           planned_use_at
                    FROM resolved
                    WHERE material_id IS NOT NULL
                    GROUP BY material_id, production_order_no, plan_status, material_name,
                             yarn->>'role', planned_use_at
                    HAVING SUM(
                               CASE
                                 WHEN NULLIF(yarn->>'usage_kg', '') IS NULL THEN 0
                                 WHEN source_quantity <= 0 THEN 0
                                 ELSE batch_quantity / source_quantity * (yarn->>'usage_kg')::numeric
                               END
                           ) > 0
                    ORDER BY planned_use_at NULLS LAST, production_order_no, material_id
                    """
                ),
                {"tenant_id": tenant_id},
            )
        ).mappings().all()

        # 预占按链路的原始毛需求全额计入，不用 WMS-PICKED 领料量冲抵：纱一旦被排产
        # 链路占住就必须从可用量里减掉，否则库存预警和后续链路会把它当成仍可支配的现货。
        result: dict[int, list[dict]] = {}
        for row in rows:
            item = dict(row)
            if Decimal(str(item["reserved_qty"] or 0)) > 0:
                result.setdefault(int(item["material_id"]), []).append(item)
        for items in result.values():
            items.sort(key=_reservation_sort_key)
        return result

    @staticmethod
    async def transit_list(
        session: AsyncSession,
        tenant_id: str,
        status: str | None = None,
    ) -> Sequence[tuple[InTransitStockModel, MaterialModel]]:
        statement = (
            select(InTransitStockModel, MaterialModel)
            .join(MaterialModel, MaterialModel.id == InTransitStockModel.material_id)
            .where(
                InTransitStockModel.tenant_id == tenant_id,
                MaterialModel.tenant_id == tenant_id,
                MaterialModel.material_type == "YARN",
            )
        )
        if status:
            statement = statement.where(InTransitStockModel.status == status.strip())
        statement = statement.order_by(InTransitStockModel.expected_arrival_at, InTransitStockModel.id)
        result = await session.execute(statement)
        return result.all()

    @staticmethod
    async def leftover_list(
        session: AsyncSession,
        tenant_id: str,
    ) -> Sequence[tuple[LeftoverYarnLotModel, MaterialModel]]:
        statement = (
            select(LeftoverYarnLotModel, MaterialModel)
            .join(MaterialModel, MaterialModel.id == LeftoverYarnLotModel.material_id)
            .where(
                LeftoverYarnLotModel.tenant_id == tenant_id,
                MaterialModel.tenant_id == tenant_id,
                MaterialModel.material_type == "YARN",
            )
            .order_by(LeftoverYarnLotModel.snapshot_at.desc(), LeftoverYarnLotModel.id)
        )
        result = await session.execute(statement)
        return result.all()

    @staticmethod
    async def purchase_plan_list(
        session: AsyncSession,
        tenant_id: str,
    ) -> Sequence[tuple[PurchaseRequirementModel, MaterialModel]]:
        statement = (
            select(PurchaseRequirementModel, MaterialModel)
            .join(MaterialModel, MaterialModel.id == PurchaseRequirementModel.material_id)
            .where(
                PurchaseRequirementModel.tenant_id == tenant_id,
                MaterialModel.tenant_id == tenant_id,
                MaterialModel.material_type == "YARN",
            )
            .order_by(PurchaseRequirementModel.required_at, PurchaseRequirementModel.id)
        )
        result = await session.execute(statement)
        return result.all()

    @staticmethod
    async def upsert_purchase_plan(
        session: AsyncSession,
        tenant_id: str,
        data: PurchasePlanUpsertSchema,
    ) -> PurchaseRequirementModel:
        material = await YarnCRUD.material_by_code(session, tenant_id, data.material_code)
        if material is None:
            raise CustomException(msg="纱线物料不存在或不属于当前租户", status_code=400)

        tenant_name = await YarnCRUD.tenant_name(session, tenant_id)
        requirement_no = data.plan_no or f"YARN-PUR-{datetime.now(timezone.utc):%Y%m%d%H%M%S}"
        row = await session.scalar(
            select(PurchaseRequirementModel).where(
                PurchaseRequirementModel.tenant_id == tenant_id,
                PurchaseRequirementModel.requirement_no == requirement_no,
            )
        )
        values = {
            "gross_required_qty": data.demand,
            "available_qty": data.available_qty,
            "shortage_qty": data.shortage_qty,
            "suggested_purchase_qty": data.suggested_purchase_qty,
            "required_at": data.required_at or datetime.now(timezone.utc) + timedelta(days=7),
            "suggested_order_at": datetime.now(timezone.utc),
            "status": YarnCRUD.to_db_status(data.status),
        }
        if row is None:
            row = PurchaseRequirementModel(
                tenant_id=tenant_id,
                tenant_name=tenant_name,
                requirement_no=requirement_no,
                material_id=material.id,
                batch_id=None,
                generated_plan_id=None,
                **values,
            )
            session.add(row)
        else:
            for field_name, field_value in values.items():
                setattr(row, field_name, field_value)
        await session.flush()
        await session.refresh(row)
        return row

    @staticmethod
    async def update_purchase_plan(
        session: AsyncSession,
        tenant_id: str,
        plan_no: str,
        data: PurchasePlanUpdateSchema,
    ) -> PurchaseRequirementModel | None:
        row = await session.scalar(
            select(PurchaseRequirementModel).where(
                PurchaseRequirementModel.tenant_id == tenant_id,
                PurchaseRequirementModel.requirement_no == plan_no,
            )
        )
        if row is None:
            return None

        values = data.model_dump(exclude_unset=True, exclude_none=True)
        # 到货数量不能超过采购数量，避免前端重复点击造成库存和到货数失真。
        if "received_qty" in values:
            received_qty = Decimal(values["received_qty"] or 0)
            purchase_qty = Decimal(row.suggested_purchase_qty or 0)
            if received_qty > purchase_qty:
                raise CustomException(msg="已到货数量不能超过采购数量", status_code=400)
        if "status" in values:
            values["status"] = YarnCRUD.to_db_status(values["status"])
        for field_name, field_value in values.items():
            setattr(row, field_name, field_value)
        await session.flush()
        await session.refresh(row)
        return row

    @staticmethod
    async def receipt_purchase_plan(
        session: AsyncSession,
        tenant_id: str,
        plan_no: str,
        quantity: Decimal,
        warehouse_code: str,
        location_code: str,
    ) -> PurchaseRequirementModel | None:
        """确认到货并创建库存批次。

        锁定采购计划行，避免两个人同时点击到货导致到货数超过采购数。
        提交事务由 db_getter 统一处理；本方法只 flush，异常时整次操作会回滚。
        """
        row = await session.scalar(
            select(PurchaseRequirementModel)
            .where(
                PurchaseRequirementModel.tenant_id == tenant_id,
                PurchaseRequirementModel.requirement_no == plan_no,
            )
            .with_for_update()
        )
        if row is None:
            return None

        if (row.status or "").upper() == "CANCELLED":
            raise CustomException(msg="已取消的采购计划不能确认到货", status_code=400)

        received_qty = Decimal(row.received_qty or 0)
        purchase_qty = Decimal(row.suggested_purchase_qty or 0)
        if quantity > purchase_qty - received_qty:
            raise CustomException(msg="本次到货数量超过剩余待到货数量", status_code=400)

        # 每次收货生成独立批次，后续可以按批次追溯本次入库来源。
        now = datetime.now(timezone.utc)
        lot = InventoryLotModel(
            tenant_id=tenant_id,
            tenant_name=row.tenant_name,
            lot_no=f"RCV-{plan_no}-{now:%Y%m%d%H%M%S%f}",
            material_id=row.material_id,
            warehouse_code=warehouse_code,
            location_code=location_code,
            on_hand_qty=quantity,
            quality_status="QUALIFIED",
            snapshot_at=now,
            source_system="APS",
            source_version="MANUAL_RECEIPT",
            status="AVAILABLE",
        )
        session.add(lot)
        row.received_qty = received_qty + quantity
        row.status = "RECEIVED" if row.received_qty >= purchase_qty else "PART_RECEIVED"
        await session.flush()
        await session.refresh(row)
        return row

    @staticmethod
    def to_front_status(db_status: str | None) -> str:
        return {
            "PROPOSED": "draft",
            "CONFIRMED": "submitted",
            "SENT": "ordered",
            "PART_RECEIVED": "partial",
            "RECEIVED": "received",
            "CANCELLED": "cancelled",
        }.get((db_status or "").upper(), "draft")

    @staticmethod
    def to_db_status(front_status: str | None) -> str:
        return {
            "draft": "PROPOSED",
            "submitted": "CONFIRMED",
            "ordered": "SENT",
            "partial": "PART_RECEIVED",
            "received": "RECEIVED",
            "cancelled": "CANCELLED",
        }.get((front_status or "").lower(), "PROPOSED")
