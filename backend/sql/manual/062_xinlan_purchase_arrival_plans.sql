BEGIN;
CREATE TABLE IF NOT EXISTS public.xinlan_purchase_arrival_plan (
    id bigserial PRIMARY KEY, tenant_id varchar(32) NOT NULL, tenant_name varchar(64),
    purchase_order_no varchar(64) NOT NULL, shipment_no varchar(64),material_id bigint NOT NULL,
    supplier_code varchar(64),batch_id bigint,planned_arrival_at timestamptz NOT NULL,
    planned_qty numeric(18,3) NOT NULL,actual_received_qty numeric(18,3) NOT NULL DEFAULT 0,
    status varchar(32) NOT NULL DEFAULT 'PLANNED',source_system varchar(32),source_version varchar(64),
    created_time timestamptz DEFAULT now(),updated_time timestamptz DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_xinlan_purchase_arrival_shipment
 ON public.xinlan_purchase_arrival_plan(tenant_id,shipment_no,material_id);
-- Allocate cumulative actual receipts to the earliest planned batches once only.
-- A changed ERP purchase quantity invalidates the old split rather than overstating supply.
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
WHERE NOT EXISTS(SELECT 1 FROM active a WHERE a.tenant_id=b.tenant_id AND a.id=b.id);
COMMIT;
