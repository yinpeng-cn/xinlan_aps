BEGIN;
-- 将历史 Oracle 计划号批次改成 APS 批次号，保留来源计划号。
-- 仅处理能在 stg_raw_x_craft_zhengliplannew.planid 找到、且尚未正式排产的旧行。
WITH legacy AS (
    SELECT b.id, b.tenant_id, b.production_order_id, b.batch_no AS legacy_plan_no, po.production_order_no
      FROM public.xinlan_production_batch b
      JOIN public.xinlan_production_order po ON po.id = b.production_order_id
      JOIN stg.stg_raw_x_craft_zhengliplannew p
        ON trim(p.planid) = b.batch_no
       AND regexp_replace(trim(p.po), '-[0-9]+$', '') = po.production_order_no
     WHERE b.status IN ('READY','MATERIAL_WAIT')
       AND b.batch_no !~ '^PB-'
), numbered AS (
    SELECT l.*,
           coalesce((
             SELECT max((regexp_match(e.batch_no, '^PB-' || '.*-P([0-9]+)$'))[1]::int)
               FROM public.xinlan_production_batch e
              WHERE e.tenant_id = l.tenant_id
                AND e.production_order_id = (l.production_order_id)
                AND e.batch_no ~ '^PB-'
           ), 0) + row_number() OVER (PARTITION BY l.tenant_id,l.production_order_no ORDER BY l.id) AS seq
      FROM legacy l
)
UPDATE public.xinlan_production_batch b
   SET source_plan_no = n.legacy_plan_no,
       batch_no = 'PB-' || n.production_order_no || '-P' || lpad(n.seq::text, 2, '0'),
       updated_time = CURRENT_TIMESTAMP,
       updated_id = 1,
       version = coalesce(b.version,0)+1
  FROM numbered n
 WHERE b.id = n.id;
COMMIT;
