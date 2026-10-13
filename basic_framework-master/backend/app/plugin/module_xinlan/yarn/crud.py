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


def _order_root(order_no: str) -> str:
    """拆单号（MW261994-01）归回 ERP 主单号（MW261994）；无数字后缀时原样返回。"""
    value = (order_no or "").strip()
    head, _, tail = value.rpartition("-")
    return head if head and tail.isdigit() else value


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
    async def formal_reservations_by_material(
        session: AsyncSession, tenant_id: str
    ) -> dict[int, list[dict]]:
        """只计算已确认正式排产批次的原纱需求。

        ``xinlan_yarn_reservation`` 里既有历史演示数据，也有采购侧台账，不能直接
        当成正式排产预占。正式预占从 CONFIRMED 计划的批次和订单工艺卡动态计算，
        既不会修改 WMS 库存，也不会把试排/采购需求扣进现货。
        """
        rows = (
            await session.execute(
                text(
                    """
                    WITH formal_batches AS (
                        SELECT b.id AS batch_id,
                               b.quantity AS batch_quantity,
                               po.production_order_no,
                               COALESCE(card.production_quantity,
                                        sol.quantity, b.quantity) AS source_quantity,
                               COALESCE(card.warp_yarns::jsonb, '[]'::jsonb) AS warp_yarns,
                               COALESCE(card.weft_yarns::jsonb, '[]'::jsonb) AS weft_yarns,
                               b.selected_yarns::jsonb AS selected_yarns,
                               MIN(t.start_at) AS planned_use_at
                        FROM public.xinlan_schedule_plan p
                        JOIN public.xinlan_schedule_task t
                          ON t.tenant_id = p.tenant_id AND t.plan_id = p.id
                         AND t.status <> 'CANCELLED'
                        JOIN public.xinlan_production_batch b
                          ON b.tenant_id = t.tenant_id AND b.id = t.batch_id
                        JOIN public.xinlan_production_order po
                          ON po.tenant_id = b.tenant_id AND po.id = b.production_order_id
                        LEFT JOIN public.xinlan_sales_order_line sol
                          ON sol.tenant_id = po.tenant_id AND sol.id = po.sales_order_line_id
                        LEFT JOIN public.xinlan_sales_order so
                          ON so.tenant_id = sol.tenant_id AND so.id = sol.sales_order_id
                        LEFT JOIN LATERAL (
                            SELECT oo.production_quantity, oo.warp_yarns, oo.weft_yarns
                            FROM public.xinlan_original_order oo
                            WHERE oo.tenant_id = po.tenant_id
                              AND oo.order_no = so.sales_order_no
                              AND (oo.seq_no = sol.line_no OR oo.seq_no IS NULL)
                            ORDER BY (oo.seq_no = sol.line_no) DESC NULLS LAST,
                                     oo.seq_no NULLS LAST, oo.id
                            LIMIT 1
                        ) card ON TRUE
                        WHERE p.tenant_id = :tenant_id
                          AND p.status = 'CONFIRMED'
                        GROUP BY b.id, b.quantity, po.production_order_no,
                                 card.production_quantity, sol.quantity,
                                 card.warp_yarns, card.weft_yarns, b.selected_yarns
                    ), yarn_rows AS (
                        SELECT fb.*, item AS yarn
                        FROM formal_batches fb
                        CROSS JOIN LATERAL jsonb_array_elements(fb.selected_yarns) item
                        WHERE fb.selected_yarns IS NOT NULL
                        UNION ALL
                        SELECT fb.*, item AS yarn
                        FROM formal_batches fb
                        CROSS JOIN LATERAL jsonb_array_elements(fb.warp_yarns || fb.weft_yarns) item
                        WHERE fb.selected_yarns IS NULL
                    ), resolved AS (
                        SELECT COALESCE(NULLIF(yarn->>'material_id', '')::bigint, m.id) AS material_id,
                               yr.production_order_no,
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
                    GROUP BY material_id, production_order_no, material_name,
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

        # 账面库存已按「入库−出库」扣掉领料量，同一笔正式排产需求若再全额预占就是双扣，
        # 会把已经在产线上的纱当成仓库缺口。领料量取自 WMS-PICKED 批次号
        # PICK-<生产单号>-<纱线编码>，拆单号先归到主单号，再按开工时间先后冲抵。
        picked: dict[tuple[int, str], Decimal] = {}
        for row in (
            await session.execute(
                text(
                    """
                    SELECT i.material_id,
                           substring(i.lot_no FROM '^PICK-([^-]+)-') AS order_no,
                           COALESCE(SUM(i.on_hand_qty), 0) AS picked_qty
                    FROM public.xinlan_inventory_lot i
                    WHERE i.tenant_id = :tenant_id
                      AND i.source_system = 'WMS-PICKED'
                      AND i.lot_no LIKE 'PICK-%'
                      AND COALESCE(i.quality_status, 'QUALIFIED') IN ('QUALIFIED', '合格')
                      AND COALESCE(i.status, 'AVAILABLE') IN ('AVAILABLE', 'ACTIVE', '可用', '在库')
                    GROUP BY 1, 2
                    """
                ),
                {"tenant_id": tenant_id},
            )
        ).mappings().all():
            order_no = str(row["order_no"] or "").strip()
            if order_no:
                picked[(int(row["material_id"]), _order_root(order_no))] = Decimal(str(row["picked_qty"] or 0))

        grouped: dict[tuple[int, str], list[dict]] = {}
        for row in rows:
            item = dict(row)
            key = (int(item["material_id"]), _order_root(str(item.get("production_order_no") or "")))
            grouped.setdefault(key, []).append(item)
        for (material_id, root), items in grouped.items():
            remaining = picked.get((material_id, root), Decimal(0))
            if remaining <= 0:
                continue
            items.sort(key=_reservation_sort_key)
            for item in items:
                if remaining <= 0:
                    break
                cut = min(Decimal(str(item["reserved_qty"] or 0)), remaining)
                item["reserved_qty"] = Decimal(str(item["reserved_qty"] or 0)) - cut
                remaining -= cut

        result: dict[int, list[dict]] = {}
        for (material_id, _root), items in grouped.items():
            for item in items:
                if Decimal(str(item["reserved_qty"] or 0)) > 0:
                    result.setdefault(material_id, []).append(item)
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
