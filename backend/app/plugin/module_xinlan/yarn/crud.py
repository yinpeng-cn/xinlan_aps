from collections.abc import Sequence
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import case, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.tenant.model import TenantModel
from app.core.exceptions import CustomException

from .model import (
    InTransitStockModel,
    InventoryLotModel,
    LeftoverYarnLotModel,
    MaterialModel,
    PurchaseReceiptModel,
    PurchaseRequirementModel,
    YarnMaterialProfileModel,
    YarnReservationModel,
)
from .schema import PurchasePlanUpdateSchema


def _reservation_sort_key(item: dict):
    planned = item.get("planned_use_at")
    return (planned is None, planned or datetime.max.replace(tzinfo=timezone.utc))


def _order_root_key(order_no: object) -> str:
    """拆单号（MW261994-01）归回 ERP 主单号（MW261994），与排产侧同口径。"""
    value = str(order_no or "").strip().casefold()
    head, _, tail = value.rpartition("-")
    return head if head and tail.isdigit() else value


class YarnCRUD:
    """纱线管理的数据访问层，只负责查表和写表。"""

    @staticmethod
    async def yarn_source_codes(session: AsyncSession, tenant_id: str | None = None) -> list[str]:
        """Four yarn pages share yarn-domain sources, never sales-order details."""
        tables = ('stg_raw_d_yarnprofile', 'stg_raw_srm_wms_yarnindtl',
                  'stg_raw_srm_wms_yarnoutdtl', 'stg_raw_srm_buy_yarnreqdtl',
                  'stg_raw_srm_prod_yarnuse')
        queries = []
        for name in tables:
            if await session.scalar(text('SELECT to_regclass(:name) IS NOT NULL'), {'name': 'stg.'+name}):
                seed_filter = " AND coalesce(to_jsonb(d)->>'memo','') NOT LIKE '辅助排程测试：备货入库%'" if name == 'stg_raw_srm_wms_yarnindtl' else ''
                queries.append(f"SELECT upper(trim(yarnstyle)) code FROM stg.{name} d WHERE nullif(trim(yarnstyle),'') IS NOT NULL{seed_filter}")
        # WMS 库存是纱线管理的直接来源。即使增量 staging 尚未包含本批
        # yarnstyle，只要库存批次已经落库，也必须把对应物料展示在库存预警页。
        if await session.scalar(text('SELECT to_regclass(:name) IS NOT NULL'), {'name': 'public.xinlan_inventory_lot'}):
            queries.append("""SELECT upper(trim(m.material_code)) code
                FROM public.xinlan_inventory_lot i
                JOIN public.xinlan_material m
                  ON m.id=i.material_id AND m.tenant_id=i.tenant_id
                WHERE m.material_type='YARN'
                  AND (CAST(:tenant AS text) IS NULL OR i.tenant_id=CAST(:tenant AS text))
                  AND upper(trim(coalesce(m.source_system,''))) NOT IN ('MOCK','DEMO','SIMULATION')
                  AND nullif(trim(m.material_code),'') IS NOT NULL
                  AND coalesce(i.on_hand_qty,0) > 0""")
        # Incremental staging is only the latest extraction window. A previously
        # imported, traceable warehouse return remains a yarn-domain source even
        # when its inbound detail is absent from that window. Never admit legacy
        # WMS_BALANCE or order-only materials through this branch.
        queries.append("""SELECT upper(trim(m.material_code)) code
            FROM public.xinlan_leftover_yarn_lot l
            JOIN public.xinlan_material m ON m.id=l.material_id AND m.tenant_id=l.tenant_id
            WHERE l.source_system='WMS-RETURN'
              AND nullif(trim(l.source_reference),'') IS NOT NULL
              AND l.leftover_lot_no='RET-' || trim(l.source_reference)
              AND m.material_type='YARN'
              AND (CAST(:tenant AS text) IS NULL OR l.tenant_id=CAST(:tenant AS text))
              AND nullif(trim(m.material_code),'') IS NOT NULL""")
        return list((await session.scalars(text(' UNION '.join(queries)), {"tenant": tenant_id})).all())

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
            MaterialModel.material_code.in_(await YarnCRUD.yarn_source_codes(session, tenant_id)),
            func.upper(func.trim(func.coalesce(MaterialModel.source_system, ''))).not_in(('MOCK', 'DEMO', 'SIMULATION')),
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
    async def stock_balances(session: AsyncSession, tenant_id: str) -> dict[int, dict]:
        """Warehouse book balance includes pending/frozen stock; usable does not."""
        lot = InventoryLotModel
        returned = func.upper(func.trim(func.coalesce(lot.source_system, ''))) == 'WMS-RETURN'
        usable = (lot.status == 'AVAILABLE') & (lot.quality_status == 'QUALIFIED') & ~returned
        rows = (await session.execute(select(
            lot.material_id, func.count().label('records'),
            func.sum(case((~returned, lot.on_hand_qty), else_=0)).label('book'),
            func.sum(case((returned, lot.on_hand_qty), else_=0)).label('returned'),
            func.sum(case((usable, lot.on_hand_qty), else_=0)).label('usable'),
        ).where(
            lot.tenant_id == tenant_id,
            lot.status.in_(('AVAILABLE', 'FROZEN', 'EXHAUSTED')),
            func.upper(func.trim(func.coalesce(lot.source_system, ''))).not_in(
                ('MOCK', 'DEMO', 'SIMULATION', 'WMS-PICKED')),
            ~func.upper(lot.lot_no).endswith('-MOCK'),
        ).group_by(lot.material_id))).mappings().all()
        return {r['material_id']: dict(r) for r in rows}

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
                func.coalesce(InventoryLotModel.source_system, '') != 'WMS-RETURN',
                func.coalesce(InventoryLotModel.source_system, '').not_in(('MOCK', 'DEMO', 'SIMULATION')),
                ~InventoryLotModel.lot_no.endswith('-MOCK'),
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
                # LY-<material code> is the legacy migration's warehouse balance,
                # not an independently returned cone lot; never add it again.
                ~select(MaterialModel.id).where(
                    MaterialModel.id == LeftoverYarnLotModel.material_id,
                    LeftoverYarnLotModel.leftover_lot_no == 'LY-' + MaterialModel.material_code,
                ).exists(),
                func.coalesce(LeftoverYarnLotModel.source_system, '') != 'WMS_BALANCE',
                LeftoverYarnLotModel.quality_level.in_(("QUALIFIED", "合格", "A")),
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
        """Only real PO schedules contribute; no inferred allocation of received quantities."""
        rows = (await session.scalars(select(PurchaseRequirementModel).where(
            PurchaseRequirementModel.tenant_id == tenant_id,
            PurchaseRequirementModel.status.in_(["SENT", "PART_RECEIVED"]),
            PurchaseRequirementModel.purchase_order_no.is_not(None),
            PurchaseRequirementModel.document_date.is_not(None),
        ))).all()
        erp_keys = set((po.strip(), material_id) for po, material_id in (await session.execute(
            select(InTransitStockModel.purchase_order_no, InTransitStockModel.material_id)
            .where(InTransitStockModel.tenant_id == tenant_id))).all() if po)
        local_counts = {}
        for po, material_id in (await session.execute(select(PurchaseRequirementModel.purchase_order_no,
                PurchaseRequirementModel.material_id).where(PurchaseRequirementModel.tenant_id == tenant_id,
                PurchaseRequirementModel.status != "CANCELLED", PurchaseRequirementModel.purchase_order_no.is_not(None)))).all():
            key = (po.strip(), material_id)
            local_counts[key] = local_counts.get(key, 0) + 1
        today = datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=8))).date()
        result = {}
        for row in rows:
            key = (row.purchase_order_no.strip(), row.material_id)
            batches = row.delivery_schedules or []
            if (not key[0] or key in erp_keys or local_counts.get(key) != 1 or not batches
                    or sum((Decimal(str(b["qty"])) for b in batches), Decimal(0)) != row.suggested_purchase_qty
                    or sum((Decimal(str(b.get("received_qty", 0))) for b in batches), Decimal(0)) != Decimal(row.received_qty or 0)):
                continue
            totals = result.setdefault(row.material_id, [Decimal(0), Decimal(0), Decimal(0)])
            for batch in row.delivery_schedules or []:
                due = date.fromisoformat(batch["date"])
                remaining = max(Decimal(0), Decimal(str(batch["qty"])) - Decimal(str(batch.get("received_qty", 0))))
                for i, horizon in enumerate((7, 14, 30)):
                    if 0 <= (due - today).days < horizon:
                        totals[i] += remaining
        return {key: tuple(value) for key, value in result.items()}

    @staticmethod
    async def supplier_suggestions(session, tenant_id):
        rows = (await session.execute(select(InTransitStockModel.material_id,
            InTransitStockModel.supplier_code, func.count().label("n"))
            .where(InTransitStockModel.tenant_id == tenant_id,
                   InTransitStockModel.supplier_code.is_not(None),
                   func.trim(InTransitStockModel.supplier_code) != "")
            .group_by(InTransitStockModel.material_id, InTransitStockModel.supplier_code)
            .order_by(func.count().desc(), InTransitStockModel.supplier_code))).all()
        result = {}
        for material_id, supplier, _ in rows:
            options = result.setdefault(material_id, [])
            supplier = supplier.strip()
            if len(options) < 8 and supplier not in options:
                options.append(supplier)
        return result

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
    async def picked_sums_by_material(
        session: AsyncSession, tenant_id: str
    ) -> dict[int, dict[tuple[str, str] | None, Decimal]]:
        """车间已领料量按「物料 + 订单主单号 + 产品号」归集。

        新版 ETL 将 Oracle 的 PO_ITEM 保存到 source_product_no；Oracle BATCHNO
        只保存在 source_wms_batch_no，绝不作为本机生产批次号使用。旧版没有产品号
        的 PICK 批次不参与产品级冲抵，避免跨产品误抵。
        """
        rows = (
            await session.execute(
                text(
                    """
                    WITH picked_lots AS (
                        SELECT i.material_id,
                               upper(trim(i.lot_no)) AS lot_no,
                               upper(trim(COALESCE(i.source_order_no, ''))) AS source_order_no,
                               upper(trim(COALESCE(i.source_product_no, ''))) AS source_product_no,
                               upper(trim(COALESCE(m.material_code, ''))) AS material_code,
                               SUM(i.on_hand_qty) AS qty
                        FROM public.xinlan_inventory_lot i
                        JOIN public.xinlan_material m
                          ON m.tenant_id = i.tenant_id AND m.id = i.material_id
                        WHERE i.tenant_id = :tenant_id
                          AND upper(trim(COALESCE(i.source_system, ''))) = 'WMS-PICKED'
                          AND COALESCE(i.status, 'AVAILABLE')
                              IN ('AVAILABLE', 'ACTIVE', '可用', '在库')
                          AND upper(trim(i.lot_no)) LIKE 'PICK-%'
                        GROUP BY i.material_id, upper(trim(i.lot_no)),
                                 upper(trim(COALESCE(i.source_order_no, ''))),
                                 upper(trim(COALESCE(i.source_product_no, ''))),
                                 upper(trim(COALESCE(m.material_code, '')))
                    ), parsed AS (
                        SELECT material_id, qty,
                               NULLIF(source_product_no, '') AS product_no,
                               CASE
                                 WHEN source_order_no <> '' THEN source_order_no
                                 WHEN material_code <> ''
                                  AND right(lot_no, length(material_code) + 1)
                                      = '-' || material_code
                                  AND length(lot_no) > length(material_code) + 6
                                 THEN substr(lot_no, 6,
                                             length(lot_no) - length(material_code) - 6)
                               END AS production_order_no
                        FROM picked_lots
                    )
                    SELECT material_id, production_order_no, product_no, SUM(qty) AS picked_qty
                    FROM parsed
                    WHERE product_no IS NOT NULL
                    GROUP BY material_id, production_order_no, product_no
                    """
                ),
                {"tenant_id": tenant_id},
            )
        ).mappings().all()
        result: dict[int, dict[tuple[str, str] | None, Decimal]] = {}
        for row in rows:
            material_id = int(row["material_id"])
            order_no = row["production_order_no"]
            product_no = str(row["product_no"] or "").strip().casefold() or None
            key = (_order_root_key(order_no), product_no) if order_no and product_no else None
            bucket = result.setdefault(material_id, {})
            bucket[key] = bucket.get(key, Decimal(0)) + Decimal(str(row["picked_qty"] or 0))
        return result

    @staticmethod
    async def scheme_reservations_by_material(
        session: AsyncSession, tenant_id: str
    ) -> dict[int, list[dict]]:
        """按已下发 MES 的本机生产批次计算原纱预占。

        先认带 ``BATCH_SCHEME_CONFIRMED`` 审计且未作废的方案，再要求该本机
        ``production_batch.batch_no`` 存在有效 MES 派工状态；未下发批次不进入
        纱线预占或领料冲抵。Oracle 的 WMS BATCHNO 不参与本机批次匹配。

        ``xinlan_yarn_reservation`` 里既有历史演示数据也有采购台账，不能当预占用；
        本函数只动态计算，不修改 WMS 库存。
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
                          ON t.tenant_id = b.tenant_id
                         AND (t.batch_id = b.id OR EXISTS (
                             SELECT 1 FROM public.xinlan_schedule_task_batch member
                             WHERE member.tenant_id = b.tenant_id
                               AND member.task_id = t.id AND member.batch_id = b.id
                         ))
                         AND t.status <> 'CANCELLED'
                        JOIN live_plans lp ON lp.plan_id = t.plan_id
                        WHERE b.tenant_id = :tenant_id
                          AND EXISTS (
                              SELECT 1
                              FROM public.xinlan_mes_csv_dispatch md
                              WHERE md.tenant_id = b.tenant_id
                                AND md.batch_no = b.batch_no
                                AND md.status IN (
                                    'WAITING_RECEIPT', 'SENT', 'PARTIAL',
                                    'RECEIVED', 'RUNNING', 'COMPLETED'
                                )
                          )
                        ORDER BY b.id, (lp.plan_status = 'CONFIRMED') DESC, lp.plan_id DESC
                    ), scheme_batches AS (
                        SELECT b.id AS batch_id,
                               b.batch_no,
                               b.quantity AS batch_quantity,
                               bp.plan_status,
                               po.production_order_no,
                               p.product_code,
                               COALESCE(card.production_quantity,
                                        sol.quantity, b.quantity) AS source_quantity,
                               COALESCE(card.warp_yarns::jsonb, '[]'::jsonb) AS warp_yarns,
                               COALESCE(card.weft_yarns::jsonb, '[]'::jsonb) AS weft_yarns,
                               b.selected_yarns::jsonb AS selected_yarns,
                               COALESCE(MIN(t.start_at), now()) AS planned_use_at
                        FROM batch_plan bp
                        JOIN public.xinlan_production_batch b ON b.id = bp.batch_id
                        JOIN public.xinlan_schedule_task t
                          ON t.tenant_id = b.tenant_id
                         AND (t.batch_id = b.id OR EXISTS (
                             SELECT 1 FROM public.xinlan_schedule_task_batch member
                             WHERE member.tenant_id = b.tenant_id
                               AND member.task_id = t.id AND member.batch_id = b.id
                         ))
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
                              AND oo.source_detail_key = sol.source_detail_key
                              AND (
                                  upper(trim(COALESCE(oo.production_product_no,
                                                          oo.order_product_no)))
                                     = upper(trim(p.product_code))
                              )
                            ORDER BY (oo.seq_no = sol.line_no) DESC NULLS LAST,
                                     oo.seq_no NULLS LAST, oo.id
                            LIMIT 1
                        ) card ON TRUE
                        GROUP BY b.id, b.batch_no, b.quantity, bp.plan_status, po.production_order_no,
                                 p.product_code,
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
                               yr.batch_no,
                               yr.production_order_no,
                               yr.product_code,
                               yr.plan_status,
                               yr.planned_use_at,
                               yarn,
                               yr.batch_quantity,
                               COALESCE(NULLIF(yarn->>'source_quantity', '')::numeric,
                                        yr.source_quantity) AS source_quantity,
                               m.material_name
                        FROM yarn_rows yr
                        LEFT JOIN public.xinlan_material m
                          ON m.tenant_id = :tenant_id
                         AND lower(trim(m.material_code)) = lower(trim(COALESCE(
                               yarn->>'material_code', yarn->>'yarn_material_code', yarn->>'yarn_code')))
                    )
                    SELECT material_id,
                           batch_no,
                           production_order_no,
                           product_code,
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
                    GROUP BY material_id, batch_no, production_order_no, product_code, plan_status, material_name,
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

        # 预占的毛需求不能直接用 WMS-PICKED 冲抵：账面库存已经排除了领料批次，
        # 若预占仍按毛需求扣，同一笔实物会被扣两次。这里把已领量按订单归集后
        # 冲抵该订单自己的预占行（按计划用料时间先抵早的），只把「尚未被实物
        # 消化掉」的开放预占交给可用量计算；调用方再把自己已领的量加回供应。
        picked_by_material = await YarnCRUD.picked_sums_by_material(session, tenant_id)
        result: dict[int, list[dict]] = {}
        for row in rows:
            item = dict(row)
            reserved = Decimal(str(item["reserved_qty"] or 0))
            if reserved <= 0:
                continue
            item["picked_offset_qty"] = Decimal(0)
            item["open_reserved_qty"] = reserved
            result.setdefault(int(item["material_id"]), []).append(item)
        for material_id, items in result.items():
            picked = dict(picked_by_material.get(material_id, {}))
            ordered = sorted(
                items,
                key=lambda item: (
                    item["planned_use_at"] is None,
                    item["planned_use_at"],
                    str(item["production_order_no"] or ""),
                ),
            )
            for item in ordered:
                key = (
                    _order_root_key(item["production_order_no"]),
                    str(item.get("product_code") or "").strip().casefold(),
                )
                remaining = picked.get(key, Decimal(0))
                if remaining <= 0:
                    continue
                offset = min(Decimal(item["reserved_qty"]), remaining)
                item["picked_offset_qty"] += offset
                item["open_reserved_qty"] -= offset
                picked[key] = remaining - offset
            # 批号解析不出订单的领料量，按计划用料时间兜底抵扣最早的行。
            unattributed = picked.pop(None, Decimal(0))
            for item in ordered:
                if unattributed <= 0:
                    break
                open_qty = Decimal(item["open_reserved_qty"])
                if open_qty <= 0:
                    continue
                offset = min(open_qty, unattributed)
                item["picked_offset_qty"] += offset
                item["open_reserved_qty"] -= offset
                unattributed -= offset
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
                MaterialModel.material_code.in_(await YarnCRUD.yarn_source_codes(session, tenant_id)),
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
                MaterialModel.material_code.in_(await YarnCRUD.yarn_source_codes(session, tenant_id)),
            )
            .where(func.coalesce(LeftoverYarnLotModel.source_system, '') != 'WMS_BALANCE')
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
                MaterialModel.material_code.in_(await YarnCRUD.yarn_source_codes(session, tenant_id)),
            )
            .order_by(PurchaseRequirementModel.required_at, PurchaseRequirementModel.id)
        )
        result = await session.execute(statement)
        return result.all()

    @staticmethod
    async def purchase_receipts(session, tenant_id):
        rows = (await session.scalars(select(PurchaseReceiptModel).where(
            PurchaseReceiptModel.tenant_id == tenant_id).order_by(
            PurchaseReceiptModel.received_at, PurchaseReceiptModel.id))).all()
        result = {}
        for receipt in rows:
            result.setdefault(receipt.requirement_no, []).append({
                "receipt_no": receipt.receipt_no, "received_at": receipt.received_at.isoformat(),
                "quantity": str(receipt.quantity), "warehouse_code": receipt.warehouse_code,
                "location_code": receipt.location_code, "lot_no": receipt.actual_lot_no,
                "inventory_lot_no": receipt.lot_no, "quality_status": receipt.quality_status, "schedule_id": receipt.schedule_id,
                "request_id": receipt.request_id, "operator": receipt.actor.get("username")})
        return result

    @staticmethod
    async def lock_purchase_key(session, tenant_id, purchase_order_no, material_id):
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"purchase-po:{tenant_id}:{purchase_order_no.strip()}:{material_id}"})

    @staticmethod
    async def erp_purchase_exists(session, tenant_id, purchase_order_no, material_id):
        return await session.scalar(select(InTransitStockModel.id).where(
            InTransitStockModel.tenant_id == tenant_id,
            func.trim(InTransitStockModel.purchase_order_no) == purchase_order_no.strip(),
            InTransitStockModel.material_id == material_id).limit(1)) is not None

    @staticmethod
    def normalize_schedules(incoming, existing, purchase_qty, require_complete=False):
        old = {item["id"]: item for item in (existing or [])}
        result, seen = [], set()
        for batch in incoming or []:
            batch = batch.model_dump(mode="json") if hasattr(batch, "model_dump") else dict(batch)
            key = str(batch["id"])
            if key in seen:
                raise CustomException(msg="分批到货计划ID重复", status_code=400)
            seen.add(key)
            received = Decimal(str(old.get(key, {}).get("received_qty", 0)))
            echoed = batch.get("received_qty")
            if echoed is not None and Decimal(str(echoed)) != received:
                raise CustomException(msg="分批实收数量只能通过收货修改", status_code=409)
            qty = Decimal(str(batch["qty"]))
            if qty < received:
                raise CustomException(msg="计划批次数量不能低于已收数量", status_code=409)
            result.append({"id": key, "date": str(batch["date"]), "qty": str(qty), "received_qty": str(received)})
        if any(Decimal(str(batch.get("received_qty", 0))) > 0 and key not in seen for key, batch in old.items()):
            raise CustomException(msg="不能删除已收货批次", status_code=409)
        total = sum((Decimal(item["qty"]) for item in result), Decimal(0))
        if total > purchase_qty or (require_complete and (not result or total != purchase_qty)):
            raise CustomException(msg="登记下单的分批计划数量合计必须等于采购量", status_code=400)
        return sorted(result, key=lambda item: (item["date"], item["id"]))

    @staticmethod
    def audit(row, actor: dict, action: str, changes: dict, reason: str | None = None):
        if not actor or not actor.get("id") or not actor.get("username"):
            raise CustomException(msg="缺少真实认证用户", status_code=401)
        now = datetime.now(timezone.utc).isoformat()
        logs = list(row.change_logs or [])
        for field, (old, new) in changes.items():
            def value(item):
                return item.isoformat() if hasattr(item, "isoformat") else str(item) if isinstance(item, Decimal) else item
            logs.append({"time": now, "operator": actor["username"], "actor": dict(actor),
                         "event": action, "field": field, "oldValue": value(old),
                         "newValue": value(new), "reason": reason})
        row.change_logs = logs

    @staticmethod
    async def locked_plan(session, tenant_id, plan_no):
        return await session.scalar(select(PurchaseRequirementModel).where(
            PurchaseRequirementModel.tenant_id == tenant_id,
            PurchaseRequirementModel.requirement_no == plan_no,
        ).with_for_update().execution_options(populate_existing=True))

    @staticmethod
    async def upsert_purchase_plan(session, tenant_id, data, actor):
        material = await YarnCRUD.material_by_code(session, tenant_id, data.material_code)
        if material is None or material.material_type != "YARN":
            raise CustomException(msg="纱线物料不存在或不属于当前租户", status_code=400)
        row = await YarnCRUD.locked_plan(session, tenant_id, data.plan_no) if data.plan_no else None
        if row is not None:
            if row.material_id != material.id:
                raise CustomException(msg="不能更换采购计划物料", status_code=409)
            if row.status != "PROPOSED":
                raise CustomException(msg="仅草稿允许重算需求快照，请使用PUT执行状态操作", status_code=409)
            if data.version is None or data.version != row.version:
                raise CustomException(msg="更新已有草稿必须提供匹配的version，请刷新", status_code=409)
            values = data.model_dump(exclude_unset=True)
            for key in ("plan_no", "material_code", "demand", "available_qty"):
                values.pop(key, None)
            return await YarnCRUD.update_purchase_plan(session, tenant_id, data.plan_no,
                                                      PurchasePlanUpdateSchema(**values), actor,
                                                      snapshot={"gross_required_qty": data.demand, "available_qty": data.available_qty})
        now = datetime.now(timezone.utc)
        values = data.model_dump(exclude={"plan_no", "material_code", "status", "version", "demand"})
        values["required_at"] = data.required_at
        values["delivery_schedules"] = YarnCRUD.normalize_schedules(data.delivery_schedules, [], data.suggested_purchase_qty)
        row = PurchaseRequirementModel(tenant_id=tenant_id,
            tenant_name=await YarnCRUD.tenant_name(session, tenant_id),
            requirement_no=str(uuid4()), material_id=material.id, gross_required_qty=data.demand,
            received_qty=Decimal("0"), status="PROPOSED", created_time=now,
            suggested_order_at=None, version=1, change_logs=[], **values)
        YarnCRUD.audit(row, actor, "created", {key: (None, value) for key, value in
            {"planNo": row.requirement_no, "status": "PROPOSED", "gross_required_qty": data.demand, **values}.items()})
        session.add(row)
        await session.flush()
        return row

    @staticmethod
    async def update_purchase_plan(session, tenant_id, plan_no, data, actor, *, snapshot=None):
        row = await YarnCRUD.locked_plan(session, tenant_id, plan_no)
        if row is None:
            return None
        from .erp_purchase_links import load_erp_purchase_links
        if await load_erp_purchase_links(session, tenant_id, [plan_no]):
            raise CustomException(msg="ERP来源采购申请只读，请在源系统维护；此处仅关联已有单据", status_code=409)
        if data.version is not None and data.version != row.version:
            raise CustomException(msg="采购计划已被其他用户修改，请刷新", status_code=409)
        values = data.model_dump(exclude_unset=True, exclude={"version"})
        if snapshot:
            if row.status != "PROPOSED":
                raise CustomException(msg="仅草稿可重算需求快照", status_code=409)
            values.update(snapshot)
        if "received_qty" in values:
            if values.pop("received_qty") != Decimal(row.received_qty or 0):
                raise CustomException(msg="到货数量只能通过收货接口变更", status_code=400)
        target = YarnCRUD.to_db_status(values.pop("status")) if values.get("status") is not None else row.status
        values.pop("status", None)
        if target in {"PART_RECEIVED", "RECEIVED"} and target != row.status:
            raise CustomException(msg="到货状态只能通过收货接口变更", status_code=409)
        allowed = {"PROPOSED": {"CONFIRMED", "CANCELLED"},
                   "CONFIRMED": {"SENT", "CANCELLED"}, "SENT": set(),
                   "PART_RECEIVED": set(), "RECEIVED": set(), "CANCELLED": set()}
        if row.status not in allowed or (target != row.status and target not in allowed[row.status]):
            raise CustomException(msg="不允许的采购计划状态流转", status_code=409)
        for key in ("suggested_purchase_qty", "shortage_qty"):
            if key in values and values[key] is None:
                raise CustomException(msg="数量不可为空", status_code=400)
        if "delivery_schedules" in values or (target == "SENT" and target != row.status):
            values["delivery_schedules"] = YarnCRUD.normalize_schedules(
                values.get("delivery_schedules", row.delivery_schedules), row.delivery_schedules,
                values.get("suggested_purchase_qty", row.suggested_purchase_qty),
                require_complete=target in {"SENT", "PART_RECEIVED"})
        elif "suggested_purchase_qty" in values:
            YarnCRUD.normalize_schedules(row.delivery_schedules, row.delivery_schedules,
                                         values["suggested_purchase_qty"])
        if "delivery_schedules" in values and sum(
                (Decimal(batch["received_qty"]) for batch in values["delivery_schedules"]), Decimal(0)
        ) != Decimal(row.received_qty or 0):
            raise CustomException(msg="历史实收数量缺少分批凭证，需核对真实凭证后迁移，不能推定分配", status_code=409)
        changes = {key: (getattr(row, key), value) for key, value in values.items()
                   if getattr(row, key) != value}
        if row.status not in {"PROPOSED", "CONFIRMED"}:
            permitted = {"delivery_schedules"} if row.status in {"SENT", "PART_RECEIVED"} else set()
            if row.status in {"SENT", "PART_RECEIVED"}:
                permitted.update(key for key in ("purchase_order_no", "document_date") if not getattr(row, key))
            if set(changes) - permitted:
                raise CustomException(msg="已下单计划仅允许调整真实分批安排，终态不可编辑", status_code=409)
        po = values.get("purchase_order_no", row.purchase_order_no)
        doc_date = values.get("document_date", row.document_date)
        if target == "SENT" and (not po or not po.strip() or not doc_date):
            raise CustomException(msg="登记下单必须提供真实外部采购单号和单据日期", status_code=400)
        if target not in {"SENT", "PART_RECEIVED"} and any(key in changes for key in ("purchase_order_no", "document_date")):
            raise CustomException(msg="外部采购单据只能在登记下单时填写", status_code=400)
        if target in {"SENT", "PART_RECEIVED"} and po and doc_date:
            await YarnCRUD.lock_purchase_key(session, tenant_id, po, row.material_id)
            duplicate = await session.scalar(select(PurchaseRequirementModel.id).where(
                PurchaseRequirementModel.tenant_id == tenant_id,
                func.trim(PurchaseRequirementModel.purchase_order_no) == po.strip(),
                PurchaseRequirementModel.material_id == row.material_id,
                PurchaseRequirementModel.id != row.id,
                PurchaseRequirementModel.status != "CANCELLED").limit(1))
            if duplicate is not None:
                raise CustomException(msg="同一外部采购单号和物料已登记其他有效采购计划", status_code=409)
        if target != row.status:
            changes["status"] = (row.status, target)
        if changes:
            action = {"CONFIRMED": "submitted", "SENT": "ordered", "CANCELLED": "cancelled"}.get(target, "updated") if target != row.status else "updated"
            YarnCRUD.audit(row, actor, action, changes, values.get("remark", row.remark))
            for key, (_, value) in changes.items():
                setattr(row, key, value)
            row.version += 1
            await session.flush()
        return row

    @staticmethod
    async def receipt_purchase_plan(session, tenant_id, plan_no, quantity, warehouse_code,
                                    location_code, request_id, actor, receipt_no, received_at, schedule_id, quality_status, actual_lot_no=None):
        if quality_status not in {"QUALIFIED", "PENDING", "UNQUALIFIED"}:
            raise CustomException(msg="必须明确提供实际收货质量状态", status_code=400)
        if received_at.tzinfo is None or received_at > datetime.now(timezone.utc):
            raise CustomException(msg="实际到货时间必须带时区且不能晚于当前时间", status_code=400)
        # Tenant/request advisory lock also serializes accidental reuse across different plans.
        # The database unique constraint remains the final integrity guard.
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                              {"key": f"purchase-receipt:{tenant_id}:{request_id}"})
        row = await YarnCRUD.locked_plan(session, tenant_id, plan_no)
        if row is None:
            return None
        from .erp_purchase_links import load_erp_purchase_links
        if await load_erp_purchase_links(session, tenant_id, [plan_no]):
            raise CustomException(msg="ERP来源采购申请按已有入库凭证展示，禁止重复手工入库", status_code=409)
        existing = await session.scalar(select(PurchaseReceiptModel).where(
            PurchaseReceiptModel.tenant_id == tenant_id, PurchaseReceiptModel.request_id == str(request_id)))
        if existing is not None:
            if (existing.requirement_no, existing.quantity, existing.warehouse_code, existing.location_code,
                    existing.receipt_no, existing.received_at, existing.schedule_id, existing.actual_lot_no, existing.quality_status) != (
                    plan_no, quantity, warehouse_code, location_code, receipt_no, received_at, str(schedule_id), actual_lot_no, quality_status):
                raise CustomException(msg="request_id 已用于不同的收货内容", status_code=409)
            return row, existing, True
        duplicate = await session.scalar(select(PurchaseReceiptModel).where(
            PurchaseReceiptModel.tenant_id == tenant_id, PurchaseReceiptModel.requirement_no == plan_no,
            PurchaseReceiptModel.receipt_no == receipt_no, PurchaseReceiptModel.schedule_id == str(schedule_id)))
        if duplicate is not None:
            raise CustomException(msg="该到货单在此计划批次已登记，请使用原request_id重试", status_code=409)
        batches = [dict(batch) for batch in row.delivery_schedules or []]
        batch = next((item for item in batches if item["id"] == str(schedule_id)), None)
        if batch is None:
            raise CustomException(msg="计划到货批次不存在", status_code=400)
        if quantity > Decimal(str(batch["qty"])) - Decimal(str(batch.get("received_qty", 0))):
            raise CustomException(msg="本次到货超过所选计划批次剩余数量", status_code=400)
        if row.status not in {"SENT", "PART_RECEIVED"}:
            raise CustomException(msg="仅已下单或部分到货计划允许收货", status_code=409)
        if not row.purchase_order_no or not row.document_date:
            raise CustomException(msg="缺少真实外部采购单据，请先核对登记", status_code=409)
        if quantity <= 0 or quantity > row.suggested_purchase_qty - Decimal(row.received_qty or 0):
            raise CustomException(msg="本次到货数量必须大于零且不能超过剩余数量", status_code=400)
        await YarnCRUD.lock_purchase_key(session, tenant_id, row.purchase_order_no, row.material_id)
        if await YarnCRUD.erp_purchase_exists(session, tenant_id, row.purchase_order_no, row.material_id):
            raise CustomException(msg="同一采购单和物料已有ERP/WMS记录，以ERP/WMS记录为准，禁止APS手工增加库存", status_code=409)
        lot_no = actual_lot_no or "RCV-" + uuid4().hex
        batch["received_qty"] = str(Decimal(str(batch.get("received_qty", 0))) + quantity)
        new_received = Decimal(row.received_qty or 0) + quantity
        new_status = "RECEIVED" if new_received == row.suggested_purchase_qty else "PART_RECEIVED"
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"purchase-lot:{tenant_id}:{warehouse_code}:{lot_no}"})
        lot = await session.scalar(select(InventoryLotModel).where(
            InventoryLotModel.tenant_id == tenant_id, InventoryLotModel.warehouse_code == warehouse_code,
            InventoryLotModel.lot_no == lot_no).with_for_update().execution_options(populate_existing=True))
        if lot is not None:
            if lot.source_system != "APS" or lot.source_version != "MANUAL_RECEIPT":
                raise CustomException(msg="ERP/WMS等外部快照库存不能手工累加；同单请同步ERP/WMS，不能假设多系统冲抵", status_code=409)
            if (lot.material_id, lot.location_code, lot.status, lot.quality_status) != (
                    row.material_id, location_code, "AVAILABLE", quality_status):
                raise CustomException(msg="实际库存批次的物料、库位或可用状态不匹配", status_code=409)
            lot.on_hand_qty += quantity
            lot.snapshot_at = received_at
        else:
            lot = InventoryLotModel(tenant_id=tenant_id, tenant_name=row.tenant_name, lot_no=lot_no,
                material_id=row.material_id, warehouse_code=warehouse_code, location_code=location_code,
                on_hand_qty=quantity, quality_status=quality_status, snapshot_at=received_at,
                source_system="APS", source_version="MANUAL_RECEIPT", status="AVAILABLE")
        YarnCRUD.audit(row, actor, "receipt", {"received_qty": (row.received_qty, new_received),
            "status": (row.status, new_status), "delivery_schedules": (row.delivery_schedules, batches), "receipt": (None, {
                "requestId": str(request_id), "quantity": str(quantity), "warehouseCode": warehouse_code,
                "locationCode": location_code, "lotNo": lot_no, "receiptNo": receipt_no,
                "receivedAt": received_at.isoformat(), "scheduleId": str(schedule_id), "qualityStatus": quality_status})})
        receipt = PurchaseReceiptModel(tenant_id=tenant_id, request_id=str(request_id),
            requirement_no=plan_no, receipt_no=receipt_no, schedule_id=str(schedule_id), actual_lot_no=actual_lot_no,
            quantity=quantity, warehouse_code=warehouse_code,
            location_code=location_code, lot_no=lot_no, quality_status=quality_status, actor=dict(actor), received_at=received_at)
        session.add_all([lot, receipt])
        row.delivery_schedules = batches
        row.received_qty, row.status = new_received, new_status
        row.version += 1
        await session.flush()
        return row, receipt, False

    @staticmethod
    def to_front_status(db_status):
        return {"PROPOSED": "draft", "CONFIRMED": "submitted", "SENT": "ordered",
                "PART_RECEIVED": "partial", "RECEIVED": "received", "CANCELLED": "cancelled"}.get(db_status, "unknown")

    @staticmethod
    def to_db_status(front_status):
        statuses = {"draft": "PROPOSED", "submitted": "CONFIRMED", "ordered": "SENT",
                    "partial": "PART_RECEIVED", "received": "RECEIVED", "cancelled": "CANCELLED", "overdue": "SENT"}
        if front_status not in statuses:
            raise CustomException(msg="未知采购状态", status_code=400)
        return statuses[front_status]
