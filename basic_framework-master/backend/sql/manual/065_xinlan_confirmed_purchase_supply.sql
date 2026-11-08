-- Request NEEDDATE is not confirmed supplier arrival. Preserve all document rows.
BEGIN;
CREATE OR REPLACE VIEW public.xinlan_purchase_supply AS
WITH plans AS (
 SELECT p.*,p.planned_arrival_at expected_arrival_at,p.planned_qty quantity,
 sum(p.planned_qty) OVER(PARTITION BY tenant_id,shipment_no,material_id,purchase_order_no) total_qty,
 coalesce(sum(p.planned_qty) OVER(PARTITION BY tenant_id,shipment_no,material_id,purchase_order_no
   ORDER BY planned_arrival_at,id ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING),0) prior_qty
 FROM public.xinlan_purchase_arrival_plan p WHERE status NOT IN ('CANCELLED','CANCELED')
), active AS (
 SELECT b.*,p.id plan_id,p.expected_arrival_at plan_at,p.quantity plan_qty,p.prior_qty
 FROM public.xinlan_in_transit_stock b JOIN plans p
 ON p.tenant_id=b.tenant_id AND p.shipment_no=b.shipment_no AND p.material_id=b.material_id
 AND p.purchase_order_no=b.purchase_order_no AND p.total_qty=b.quantity
)
SELECT tenant_id,id transit_id,material_id,purchase_order_no,order_no,plan_at expected_arrival_at,
 greatest(plan_qty-greatest(coalesce(actual_received_qty,0)-prior_qty,0),0) pending_qty,status
FROM active
UNION ALL
SELECT b.tenant_id,b.id,b.material_id,b.purchase_order_no,b.order_no,b.expected_arrival_at,
 greatest(b.quantity-coalesce(b.actual_received_qty,0),0),b.status
FROM public.xinlan_in_transit_stock b
WHERE coalesce(b.source_system,'SCM') <> 'SCM'
  AND NOT EXISTS(SELECT 1 FROM active a WHERE a.tenant_id=b.tenant_id AND a.id=b.id)
UNION ALL
SELECT r.tenant_id, -r.id AS transit_id, r.material_id, r.purchase_order_no,
       NULL::varchar(255) AS order_no,
       ((batch->>'date')::date::timestamp AT TIME ZONE 'Asia/Shanghai') AS expected_arrival_at,
       greatest((batch->>'qty')::numeric - coalesce((batch->>'received_qty')::numeric,0),0) AS pending_qty,
       r.status
FROM public.xinlan_purchase_requirement r
CROSS JOIN LATERAL jsonb_array_elements(r.delivery_schedules::jsonb) batch
WHERE r.status IN ('SENT','PART_RECEIVED')
  AND nullif(trim(r.purchase_order_no),'') IS NOT NULL AND r.document_date IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM public.xinlan_in_transit_stock erp
      WHERE erp.tenant_id=r.tenant_id AND erp.material_id=r.material_id
        AND trim(erp.purchase_order_no)=trim(r.purchase_order_no))
  AND NOT EXISTS (SELECT 1 FROM public.xinlan_purchase_requirement other_plan
      WHERE other_plan.tenant_id=r.tenant_id AND other_plan.material_id=r.material_id
        AND trim(other_plan.purchase_order_no)=trim(r.purchase_order_no)
        AND other_plan.id<>r.id AND other_plan.status<>'CANCELLED')
  AND (SELECT sum((b->>'qty')::numeric) FROM jsonb_array_elements(r.delivery_schedules::jsonb) b)
      = r.suggested_purchase_qty
  AND (SELECT sum(coalesce((b->>'received_qty')::numeric,0)) FROM jsonb_array_elements(r.delivery_schedules::jsonb) b)
      = coalesce(r.received_qty,0);
COMMIT;
