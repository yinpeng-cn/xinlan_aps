-- 将仍显示为 Oracle 整理/工艺计划号（例如 ZL260922008）的历史批次，
-- 统一转换为 APS 批次号 PB-订单号-P序号，并保留原号到 source_plan_no。
-- 050 只处理 READY/MATERIAL_WAIT；本脚本补齐已经确认或正式排产的历史批次。
BEGIN;

ALTER TABLE public.xinlan_production_batch
  ADD COLUMN IF NOT EXISTS source_plan_no varchar(128);

WITH legacy AS (
    SELECT b.id,
           b.tenant_id,
           b.production_order_id,
           b.batch_no AS legacy_plan_no,
           po.production_order_no
      FROM public.xinlan_production_batch b
      JOIN public.xinlan_production_order po
        ON po.tenant_id = b.tenant_id
       AND po.id = b.production_order_id
      JOIN stg.stg_raw_x_craft_zhengliplannew p
        ON trim(p.planid) = trim(b.batch_no)
       AND regexp_replace(trim(p.po), '-[0-9]+$', '') = po.production_order_no
     WHERE b.batch_no !~ '^PB-'
       AND b.status NOT IN ('CANCELLED', 'CANCELED')
), numbered AS (
    SELECT l.*,
           COALESCE((
               SELECT MAX((regexp_match(e.batch_no, '^PB-.*-P([0-9]+)$'))[1]::integer)
                 FROM public.xinlan_production_batch e
                WHERE e.tenant_id = l.tenant_id
                  AND e.production_order_id = l.production_order_id
                  AND e.batch_no ~ '^PB-.*-P[0-9]+$'
           ), 0)
           + ROW_NUMBER() OVER (
               PARTITION BY l.tenant_id, l.production_order_id
               ORDER BY l.id
           ) AS seq
      FROM legacy l
)
UPDATE public.xinlan_production_batch b
   SET source_plan_no = COALESCE(b.source_plan_no, n.legacy_plan_no),
       batch_no = 'PB-' || n.production_order_no || '-P' || LPAD(n.seq::text, 2, '0'),
       updated_time = CURRENT_TIMESTAMP,
       updated_id = 1,
       version = COALESCE(b.version, 0) + 1
  FROM numbered n
 WHERE b.id = n.id;

COMMIT;

-- 复核：结果应为空。
SELECT po.production_order_no, b.id, b.batch_no, b.source_plan_no, b.status
  FROM public.xinlan_production_batch b
  JOIN public.xinlan_production_order po ON po.id = b.production_order_id
 WHERE b.batch_no !~ '^PB-'
   AND b.status NOT IN ('CANCELLED', 'CANCELED')
 ORDER BY po.production_order_no, b.id;
