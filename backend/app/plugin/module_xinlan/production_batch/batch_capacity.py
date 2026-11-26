"""Resolve a single-batch capacity from confirmed schemes for the same product and spec."""

import json
from decimal import Decimal, InvalidOperation

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.utils.system_param_util import get_json_param

from .order_card import ORDER_CARD_SELECT

_HISTORICAL_CAPACITY_SQL = text(
    """
    WITH requested AS MATERIALIZED (
        SELECT order_id, product_id, upper(btrim(product_spec)) AS product_spec
        FROM jsonb_to_recordset(CAST(:orders AS jsonb))
            AS input(order_id bigint, product_id bigint, product_spec text)
    ), latest_rounds AS (
        SELECT DISTINCT ON (po.id, audit.after_json ->> 'round')
               po.production_order_no, sol.product_id,
               upper(btrim(CASE WHEN audit.after_json ? 'productSpec'
                   THEN audit.after_json ->> 'productSpec' ELSE card.product_spec END)) AS product_spec,
               audit.after_json, audit.change_type, audit.operated_at, audit.id
        FROM public.xinlan_production_order po
        JOIN public.xinlan_sales_order_line sol
          ON sol.tenant_id = po.tenant_id AND sol.id = po.sales_order_line_id
        JOIN public.xinlan_schedule_change_audit audit
          ON audit.tenant_id = po.tenant_id
         AND audit.after_json ->> 'productionOrderNo' = po.production_order_no
         AND audit.change_type IN ('BATCH_SCHEME_CONFIRMED', 'BATCH_SCHEME_ROLLED_BACK')
        LEFT JOIN public.xinlan_sales_order so
          ON so.tenant_id = sol.tenant_id AND so.id = sol.sales_order_id
        LEFT JOIN public.xinlan_product p
          ON p.tenant_id = sol.tenant_id AND p.id = sol.product_id
        LEFT JOIN LATERAL (
    """
    + ORDER_CARD_SELECT
    + """
        ) card ON NOT (audit.after_json ? 'productSpec')
        WHERE po.tenant_id = :tenant_id
          AND po.status <> 'CANCELLED' AND sol.status <> 'CANCELLED'
          AND sol.product_id IN (SELECT product_id FROM requested)
        ORDER BY po.id, audit.after_json ->> 'round', audit.operated_at DESC, audit.id DESC
    )
    SELECT DISTINCT ON (requested.order_id)
           requested.order_id, history.production_order_no, qty.capacity
    FROM requested
    JOIN latest_rounds history
      ON history.product_id = requested.product_id AND history.product_spec = requested.product_spec
    CROSS JOIN LATERAL (
        SELECT CASE WHEN history.after_json ->> 'capacity' ~ '^[0-9]{1,5}([.][0-9]+)?$'
                    THEN CAST(history.after_json ->> 'capacity' AS numeric) END AS capacity
    ) qty
    WHERE history.change_type = 'BATCH_SCHEME_CONFIRMED'
      AND COALESCE(history.after_json ->> 'status', '') <> '已撤销'
      AND (NOT (history.after_json ? 'productId')
           OR history.after_json ->> 'productId' = CAST(history.product_id AS text))
      AND qty.capacity > 0 AND qty.capacity <= 50000
    -- 审计随重排转记时 operated_at 会变，用原确认时间确定跨订单继承顺序。
    ORDER BY requested.order_id,
             COALESCE(NULLIF(history.after_json ->> 'confirmedAt', ''),
                      to_char(history.operated_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"+00:00"')) DESC,
             history.id DESC
    """
)


async def read_batch_rules(session: AsyncSession, tenant_id: str) -> dict:
    rules = await get_json_param("xinlan_operational_rules", session, tenant_id=tenant_id)
    batch = rules.get("batch")
    return batch if isinstance(batch, dict) else {}


async def apply_batch_capacities(session: AsyncSession, tenant_id: str, contexts: list[dict]) -> None:
    """Apply history first, then retain the product mapping or the system's default."""
    orders = []
    for context in contexts:
        product_id = (context.get("product") or {}).get("product_id")
        product_spec = ((context.get("order_process_card") or {}).get("product_spec") or "").strip()
        if product_id and product_spec:
            orders.append({
                "order_id": context["production_order_id"],
                "product_id": product_id,
                "product_spec": product_spec,
            })

    matches = {}
    if orders:
        result = await session.execute(_HISTORICAL_CAPACITY_SQL, {
            "tenant_id": tenant_id,
            "orders": json.dumps(orders),
        })
        matches = {row["order_id"]: row for row in result.mappings()}

    without_capacity = []
    for context in contexts:
        history = matches.get(context["production_order_id"])
        context["batch_capacity_history_order_no"] = history["production_order_no"] if history else None
        if history:
            context["batch_capacity"] = history["capacity"]
        if not context.get("batch_capacity"):
            without_capacity.append(context)

    if without_capacity:
        rules = await read_batch_rules(session, tenant_id)
        try:
            default = Decimal(str(rules.get("max_batch_qty", 4000)))
        except InvalidOperation:
            default = Decimal(4000)
        if not default.is_finite() or default <= 0:
            default = Decimal(4000)
        for context in without_capacity:
            context["batch_capacity"] = default
