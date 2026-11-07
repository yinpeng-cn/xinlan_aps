-- Manual deployment only. This file has NOT been run against the business database.
-- Preserve historical unknown values; never synthesize external documents or arrival plans.
BEGIN;
ALTER TABLE public.xinlan_purchase_requirement
    ADD COLUMN IF NOT EXISTS supplier_code varchar(150),
    ADD COLUMN IF NOT EXISTS unit_price numeric(18,4),
    ADD COLUMN IF NOT EXISTS horizon integer,
    ADD COLUMN IF NOT EXISTS source varchar(128),
    ADD COLUMN IF NOT EXISTS urgency varchar(32),
    ADD COLUMN IF NOT EXISTS remark varchar(2000),
    ADD COLUMN IF NOT EXISTS purchase_order_no varchar(64),
    ADD COLUMN IF NOT EXISTS document_date date,
    ADD COLUMN IF NOT EXISTS created_time timestamptz,
    ADD COLUMN IF NOT EXISTS version integer NOT NULL DEFAULT 1,
    ADD COLUMN IF NOT EXISTS change_logs json NOT NULL DEFAULT '[]'::json,
    ADD COLUMN IF NOT EXISTS delivery_schedules json NOT NULL DEFAULT '[]'::json;
ALTER TABLE public.xinlan_purchase_requirement ALTER COLUMN required_at DROP NOT NULL;
-- A manually created purchase plan can have no scheduling demand snapshot yet.
ALTER TABLE public.xinlan_purchase_requirement
    DROP CONSTRAINT IF EXISTS xinlan_purchase_requirement_gross_required_qty_check;
ALTER TABLE public.xinlan_purchase_requirement
    ADD CONSTRAINT xinlan_purchase_requirement_gross_required_qty_check CHECK (gross_required_qty >= 0);
CREATE TABLE IF NOT EXISTS public.xinlan_purchase_receipt (
    id bigserial PRIMARY KEY,
    tenant_id varchar(32) NOT NULL,
    request_id varchar(36) NOT NULL,
    requirement_no varchar(64) NOT NULL,
    receipt_no varchar(64) NOT NULL,
    schedule_id varchar(36) NOT NULL,
    actual_lot_no varchar(64),
    quality_status varchar(32) NOT NULL CHECK (quality_status IN ('QUALIFIED','PENDING','UNQUALIFIED')),
    quantity numeric(18,3) NOT NULL CHECK (quantity > 0),
    warehouse_code varchar(64) NOT NULL,
    location_code varchar(64) NOT NULL,
    lot_no varchar(64) NOT NULL,
    actor json NOT NULL,
    received_at timestamptz NOT NULL,
    CONSTRAINT xinlan_purchase_receipt_request_uk UNIQUE (tenant_id,request_id),
    CONSTRAINT xinlan_purchase_receipt_document_uk UNIQUE (tenant_id,requirement_no,receipt_no,schedule_id)
);
CREATE INDEX IF NOT EXISTS idx_xinlan_purchase_receipt_plan
    ON public.xinlan_purchase_receipt(tenant_id,requirement_no);
COMMENT ON COLUMN public.xinlan_purchase_requirement.purchase_order_no IS 'User supplied real external PO; registration only, no ERP writeback';
COMMENT ON COLUMN public.xinlan_purchase_requirement.delivery_schedules IS 'Real planned batches: id/date/qty/server-owned received_qty; no inferred allocation';
CREATE INDEX IF NOT EXISTS idx_xinlan_purchase_requirement_po_material
    ON public.xinlan_purchase_requirement(tenant_id,material_id,(btrim(purchase_order_no)));
CREATE INDEX IF NOT EXISTS idx_xinlan_in_transit_po_material
    ON public.xinlan_in_transit_stock(tenant_id,material_id,(btrim(purchase_order_no)));
-- Extend the 062 ERP branch unchanged; ERP any-state presence suppresses local supply.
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
WHERE NOT EXISTS(SELECT 1 FROM active a WHERE a.tenant_id=b.tenant_id AND a.id=b.id)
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
