"""Bounded, read-only order summaries; proposals and audit details stay on context."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .service import _BATCH_SELECT
from .order_card import ORDER_CARD_SELECT
from .history_projection import project_contexts
from .batch_capacity import apply_batch_capacities
from .production_stage import load_production_stage_facts

_SUMMARY_SQL = (
    """
WITH eligible AS MATERIALIZED (
    SELECT po.* FROM public.xinlan_production_order po
    JOIN public.xinlan_sales_order_line sol
      ON sol.tenant_id = po.tenant_id AND sol.id = po.sales_order_line_id
    WHERE po.tenant_id = :tenant_id AND po.status <> 'CANCELLED'
      AND sol.status <> 'CANCELLED'
      AND EXISTS (SELECT 1 FROM public.xinlan_production_batch b
                  WHERE b.tenant_id = po.tenant_id AND b.production_order_id = po.id
                    AND b.status <> 'CANCELLED')
), selected AS MATERIALIZED (
    SELECT * FROM eligible ORDER BY id LIMIT :page_size OFFSET :offset
), batch_rows AS MATERIALIZED (
"""
    + str(_BATCH_SELECT)
    + """
    AND b.production_order_id IN (SELECT id FROM selected)
), snapshots AS MATERIALIZED (
    SELECT DISTINCT ON (a.after_json ->> 'productionOrderNo', a.after_json ->> 'round')
           a.after_json, a.operated_at, a.id
    FROM public.xinlan_schedule_change_audit a
    WHERE a.tenant_id = :tenant_id
      AND a.change_type IN ('BATCH_SCHEME_CONFIRMED', 'BATCH_SCHEME_ROLLED_BACK')
      AND a.after_json ->> 'productionOrderNo' IN (SELECT production_order_no FROM selected)
    ORDER BY a.after_json ->> 'productionOrderNo', a.after_json ->> 'round',
             a.operated_at DESC, a.id DESC
)
SELECT (SELECT COUNT(*) FROM eligible) AS total,
       COALESCE(jsonb_agg(payload.context ORDER BY payload.id), '[]'::jsonb) AS items
FROM (
    SELECT po.id, jsonb_build_object(
        'detail_loaded', false,
        'production_order_no', po.production_order_no,
        'production_order_id', po.id,
        'production_order', to_jsonb(po),
        'sales_order', to_jsonb(so), 'customer', to_jsonb(c),
        'product', to_jsonb(p) || jsonb_build_object('product_id', p.id),
        'order_detail', to_jsonb(sol) || jsonb_build_object(
            'sales_order_line_id', sol.id, 'sales_order_quantity', sol.quantity,
            'quantity_unit', po.quantity_unit),
        'order_process_card', to_jsonb(card),
        'process_binding', to_jsonb(binding),
        'process_card', jsonb_build_object(
            'route_id', first_batch.route_id, 'route_code', route.route_code,
            'route_version', route.route_version, 'route_status', route.status,
            'operations', COALESCE(operations.rows, '[]'::jsonb)),
        'scheduling_parameters', parameters.value,
        'resource_candidates', COALESCE(resources.rows, '[]'::jsonb),
        'batch_capacity', resources.capacity,
        'batches', COALESCE(batches.rows, '[]'::jsonb),
        'scheme_history', COALESCE(history.rows, '[]'::jsonb),
        'scheme_history_all', COALESCE((SELECT jsonb_agg(a.after_json ORDER BY a.operated_at, a.id)
            FROM snapshots a WHERE a.after_json ->> 'productionOrderNo' = po.production_order_no), '[]'::jsonb),
        'tail_batches', COALESCE(history.latest -> 'tailBatches', '[]'::jsonb)
    ) AS context
    FROM selected po
    LEFT JOIN public.xinlan_sales_order_line sol
      ON sol.tenant_id = po.tenant_id AND sol.id = po.sales_order_line_id
    LEFT JOIN public.xinlan_sales_order so
      ON so.tenant_id = sol.tenant_id AND so.id = sol.sales_order_id
    LEFT JOIN public.xinlan_customer c ON c.tenant_id = so.tenant_id AND c.id = so.customer_id
    LEFT JOIN public.xinlan_product p ON p.tenant_id = sol.tenant_id AND p.id = sol.product_id
    LEFT JOIN LATERAL (
        SELECT b.route_id FROM batch_rows b WHERE b.production_order_id = po.id
        ORDER BY CASE WHEN b.batch_no ~ '-P[0-9]+$'
                 THEN substring(b.batch_no FROM '-P([0-9]+)$')::integer ELSE 2147483647 END, b.id
        LIMIT 1
    ) first_batch ON true
    LEFT JOIN public.xinlan_process_route route
      ON route.tenant_id = po.tenant_id AND route.id = first_batch.route_id
    LEFT JOIN LATERAL (
"""
    + ORDER_CARD_SELECT
    + """
    ) card ON true
    LEFT JOIN LATERAL (
        SELECT route_id, route_version, technical_owner_name, bound_at, status, remark
        FROM public.xinlan_production_order_process_binding
        WHERE tenant_id = po.tenant_id AND production_order_id = po.id AND status = 'ACTIVE'
        ORDER BY bound_at DESC, id DESC LIMIT 1
    ) binding ON true
    LEFT JOIN LATERAL (
        SELECT jsonb_agg(to_jsonb(o) || jsonb_build_object(
                   'operation_id', o.id, 'operation_ref_id', o.operation_id,
                   'operation_code', op.operation_code, 'operation_name', op.operation_name)
                   ORDER BY o.seq_no, o.id) AS rows
        FROM public.xinlan_process_operation o
        LEFT JOIN public.xinlan_operation op ON op.tenant_id = o.tenant_id AND op.id = o.operation_id
        WHERE o.tenant_id = po.tenant_id AND o.route_id = first_batch.route_id
    ) operations ON true
    LEFT JOIN LATERAL (
        SELECT NULLIF(trim(k.zhizhoulei), '') AS beam_type,
               NULLIF(trim(k.guige), '') AS beam_specification
        FROM stg.stg_raw_x_zhizaozhizhougongyika k
        WHERE NULLIF(trim(card.product_spec), '') IS NOT NULL
          AND NULLIF(trim(k.guige), '') IS NOT NULL
          AND upper(trim(k.guige)) = upper(trim(card.product_spec))
          AND NULLIF(trim(k.zhizhoulei), '') IS NOT NULL
        ORDER BY CASE WHEN upper(coalesce(k.status, '')) IN ('已上机', 'ACTIVE', '有效') THEN 0 ELSE 1 END,
                 k.etl_ts DESC NULLS LAST, k.id DESC NULLS LAST
        LIMIT 1
    ) tech_beam ON true
    LEFT JOIN LATERAL (
        SELECT to_jsonb(sp) || jsonb_build_object(
            'warp_material_code', warp.material_code, 'warp_material_name', warp.material_name,
            'weft_material_code', weft.material_code, 'weft_material_name', weft.material_name,
            'beam_code', beam.beam_code,
            -- 织轴轴型来自订单规格匹配的织轴工艺卡；参数表只作为旧数据回退。
            'beam_type', coalesce(tech_beam.beam_type, beam.beam_type, sp.beam_type),
            'beam_specification', coalesce(tech_beam.beam_specification, beam.specification),
            'beam_width', beam.width,
            'comb_code', comb.comb_code, 'comb_specification', comb.specification,
            'comb_no', comb.comb_no, 'comb_width', comb.width) AS value
        FROM public.xinlan_product_scheduling_parameter sp
        LEFT JOIN public.xinlan_material warp ON warp.tenant_id = sp.tenant_id AND warp.id = sp.warp_material_id
        LEFT JOIN public.xinlan_material weft ON weft.tenant_id = sp.tenant_id AND weft.id = sp.weft_material_id
        LEFT JOIN public.xinlan_beam beam ON beam.tenant_id = sp.tenant_id AND beam.id = sp.beam_id
        LEFT JOIN public.xinlan_comb comb ON comb.tenant_id = sp.tenant_id AND comb.id = sp.comb_id
        WHERE sp.tenant_id = po.tenant_id AND sp.product_id = p.id
          AND sp.route_id = first_batch.route_id AND sp.status = 'ACTIVE'
        ORDER BY sp.effective_from DESC, sp.id DESC LIMIT 1
    ) parameters ON true
    LEFT JOIN LATERAL (
        SELECT jsonb_agg(jsonb_build_object(
                   'operation_id', ranked.operation_id, 'resource_type', ranked.resource_type,
                   'resource_code', ranked.resource_code, 'mapping_type', ranked.mapping_type,
                   'min_batch_qty', ranked.min_batch_qty, 'max_batch_qty', ranked.max_batch_qty,
                   'operation_code', ranked.operation_code, 'operation_name', ranked.operation_name,
                   'machine_id', ranked.machine_id, 'machine_name', ranked.machine_name,
                   'machine_code', ranked.machine_code, 'machine_type', ranked.machine_type,
                   'machine_model', ranked.machine_model, 'machine_status', ranked.machine_status,
                   'workshop_id', ranked.workshop_id, 'workshop_code', ranked.workshop_code,
                   'workshop_name', ranked.workshop_name)
                   ORDER BY ranked.operation_id, ranked.resource_type, ranked.resource_code) AS rows,
               -- 单批容量只取本产品自己的映射，同类产品的映射只提供候选设备。
               (SELECT MIN(m2.max_batch_qty)
                  FROM public.xinlan_product_resource_mapping m2
                 WHERE m2.tenant_id = po.tenant_id AND m2.product_id = p.id
                   AND m2.status = 'ACTIVE' AND m2.max_batch_qty > 0) AS capacity
        FROM (
            -- 候选设备按面料类别展开，与排产 _load_mapping_scope 同口径；同一工序
            -- 同一设备只保留一行，本产品自己的映射优先。
            SELECT DISTINCT ON (m.operation_id, m.resource_type, m.resource_code)
                   m.operation_id, m.resource_type, m.resource_code, m.mapping_type,
                   m.min_batch_qty, m.max_batch_qty, op.operation_code, op.operation_name,
                   machine.id AS machine_id, machine.machine_name, machine.machine_code,
                   machine.machine_type, machine.machine_model, machine.status AS machine_status,
                   workshop.id AS workshop_id, workshop.workshop_code, workshop.workshop_name
            FROM public.xinlan_product_resource_mapping m
            LEFT JOIN public.xinlan_operation op
              ON op.tenant_id = m.tenant_id AND op.id = m.operation_id
            LEFT JOIN public.xinlan_machine machine
              ON machine.tenant_id = m.tenant_id AND machine.machine_code = m.resource_code
            LEFT JOIN public.xinlan_workshop workshop
              ON workshop.tenant_id = machine.tenant_id AND workshop.id = machine.workshop_id
            WHERE m.tenant_id = po.tenant_id AND m.status = 'ACTIVE'
              AND m.operation_id IN (
                  SELECT o.operation_id FROM public.xinlan_process_operation o
                  WHERE o.tenant_id = po.tenant_id AND o.route_id = first_batch.route_id
              )
              AND m.product_id IN (
                  SELECT sibling.id FROM public.xinlan_product sibling
                  WHERE sibling.tenant_id = po.tenant_id
                    AND (
                        sibling.id = p.id
                        OR (
                            NULLIF(btrim(p.product_category), '') IS NOT NULL
                            AND NULLIF(btrim(sibling.product_category), '')
                                = NULLIF(btrim(p.product_category), '')
                        )
                    )
              )
            ORDER BY m.operation_id, m.resource_type, m.resource_code,
                     CASE WHEN m.product_id = p.id THEN 0 ELSE 1 END, m.id
        ) ranked
    ) resources ON true
    LEFT JOIN LATERAL (
        SELECT jsonb_agg(to_jsonb(b) ORDER BY CASE WHEN b.batch_no ~ '-P[0-9]+$'
                   THEN substring(b.batch_no FROM '-P([0-9]+)$')::integer ELSE 2147483647 END, b.id) AS rows
        FROM batch_rows b WHERE b.production_order_id = po.id
    ) batches ON true
    LEFT JOIN LATERAL (
        SELECT jsonb_agg(a.after_json ORDER BY a.operated_at, a.id) AS rows,
               (jsonb_agg(a.after_json ORDER BY a.operated_at DESC, a.id DESC) -> 0) AS latest
        FROM snapshots a WHERE a.after_json ->> 'productionOrderNo' = po.production_order_no
          AND COALESCE(a.after_json ->> 'status', '') <> '已撤销'
    ) history ON true
) payload
"""
)


async def list_order_summaries(
    session: AsyncSession, tenant_id: str, page: int = 1, page_size: int = 200
) -> dict:
    # Also bound internal calls, so a caller cannot accidentally request the entire pool.
    if page < 1 or not 1 <= page_size <= 200:
        raise ValueError("page must be positive and page_size must be between 1 and 200")
    result = await session.execute(
        text(_SUMMARY_SQL),
        {
            "tenant_id": tenant_id,
            "page_size": page_size,
            "offset": (page - 1) * page_size,
        },
    )
    row = result.mappings().one()
    items = row["items"]
    stage_facts = await load_production_stage_facts(
        session,
        tenant_id,
        [int(item["production_order_id"]) for item in items if item.get("production_order_id") is not None],
    )
    for item in items:
        facts = stage_facts.get(int(item["production_order_id"])) if item.get("production_order_id") else None
        item["production_stage"] = facts["production_stage"] if facts else "待确认"
        item["production_stage_facts"] = facts
    await apply_batch_capacities(session, tenant_id, items)
    items = await project_contexts(session, tenant_id, items)
    total = row["total"]
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "has_more": page * page_size < total,
    }
