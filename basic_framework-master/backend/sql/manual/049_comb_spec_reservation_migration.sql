-- 钢筘规格级库存/时窗预占迁移
-- 协议 §11：库存总量 - 在机数量 - 目标时窗规格预占数量。
-- 本脚本不改纱线库存，也不把 WMS-PICKED 计入排产供给。
BEGIN;

ALTER TABLE public.xinlan_resource_reservation
    ADD COLUMN IF NOT EXISTS resource_specification varchar(128),
    ADD COLUMN IF NOT EXISTS reserved_qty numeric(18,3) NOT NULL DEFAULT 1;

ALTER TABLE public.xinlan_schedule_task
    ADD COLUMN IF NOT EXISTS reed_specification varchar(128),
    ADD COLUMN IF NOT EXISTS reed_required_qty numeric(18,3) NOT NULL DEFAULT 1;

CREATE TABLE IF NOT EXISTS public.xinlan_bak_comb_spec_reservation_20261019 AS
SELECT *
  FROM public.xinlan_resource_reservation
 WHERE resource_type = 'COMB';

CREATE TABLE IF NOT EXISTS public.xinlan_bak_comb_spec_task_20261019 AS
SELECT *
  FROM public.xinlan_schedule_task
 WHERE id IN (
       SELECT task_id
         FROM public.xinlan_resource_reservation
        WHERE resource_type = 'COMB'
 );

UPDATE public.xinlan_schedule_task t
   SET reed_specification = replace(replace(trim(p.reed_specification), '/', '·'), ' ', ''),
       reed_required_qty = GREATEST(COALESCE(p.required_reed_qty, 1), 1),
       updated_time = CURRENT_TIMESTAMP,
       version = COALESCE(t.version, 0) + 1
  FROM public.xinlan_product_scheduling_parameter p,
       public.xinlan_production_batch b,
       public.xinlan_production_order po,
       public.xinlan_sales_order_line sol
 WHERE b.id = t.batch_id
   AND b.route_id = p.route_id
   AND po.id = b.production_order_id
   AND sol.id = po.sales_order_line_id
   AND p.tenant_id = t.tenant_id
   AND p.product_id = sol.product_id
   AND p.status = 'ACTIVE'
   AND NULLIF(trim(p.reed_specification), '') IS NOT NULL;

UPDATE public.xinlan_resource_reservation r
   SET resource_specification = replace(replace(trim(c.specification), '/', '·'), ' ', ''),
       resource_code = replace(replace(trim(c.specification), '/', '·'), ' ', ''),
       reserved_qty = GREATEST(COALESCE(t.reed_required_qty, 1), 1),
       updated_time = CURRENT_TIMESTAMP,
       version = COALESCE(r.version, 0) + 1
  FROM public.xinlan_comb c,
       public.xinlan_schedule_task t
 WHERE r.resource_type = 'COMB'
   AND t.id = r.task_id
   AND c.tenant_id = r.tenant_id
   AND c.comb_code = r.resource_code
   AND NULLIF(trim(c.specification), '') IS NOT NULL;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
          FROM public.xinlan_resource_reservation
         WHERE resource_type = 'COMB'
           AND status = 'HELD'
           AND (resource_specification IS NULL OR reserved_qty IS NULL)
    ) THEN
        RAISE EXCEPTION '仍有活动钢筘预占没有规格或数量，停止提交';
    END IF;
END $$;

COMMIT;
