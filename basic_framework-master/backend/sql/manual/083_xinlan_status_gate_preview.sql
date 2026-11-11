-- ============================================================================
-- 083 · 选单状态闸门预演（只读，不写库）
-- 口径（2026-11-11 用户拍板）：
--   排除值 = 备纱中 / 已排产 / 生产中 / 已关闭 / 关闭 / 生产完成（11-11 同日移除 已下达）；
--   但只拦「PG 里还没有这条明细」的新单，已迁过的老单继续迁移；
--   已关闭 / 关闭 / 生产完成 视为同一种终结态 → 明细落 CANCELLED、路线一并置 INACTIVE。
-- 回填本身在 Node-RED 内联 99 的清洗段里（幂等），本文件只用来预估影响面。
-- 跑法：
--   psql -h 127.0.0.1 -p 5432 -U xinlan -d xinlan_auxiliary_schedule \
--        -v ON_ERROR_STOP=1 -f basic_framework-master/backend/sql/manual/083_xinlan_status_gate_preview.sql
-- ============================================================================
WITH s AS (
  SELECT trim(d.idkey) AS idkey,
         COALESCE(NULLIF(TRIM(h.popo_type), ''), NULLIF(TRIM(d.batchcode), '')) AS category,
         COALESCE(d.manufactureqty, 0) AS mq,
         TRIM(COALESCE(d.jingchangamount, '')) AS jc,
         COALESCE(TRIM(d.status), '') AS st,
         EXISTS (SELECT 1 FROM public.xinlan_sales_order_line g
                 WHERE UPPER(TRIM(g.source_detail_key)) = UPPER(TRIM(d.idkey))) AS in_pg
    FROM stg.aps_order_detail d
    LEFT JOIN stg.stg_raw_x_customorder h
           ON UPPER(TRIM(h.orderno)) = UPPER(TRIM(d.orderid))
)
SELECT CASE
         WHEN category IS DISTINCT FROM '牛仔' THEN '非牛仔（' || coalesce(category,'未分类') || '）'
         WHEN mq <= 0 THEN '生产数量<=0（出库存/样品）'
         WHEN NOT (jc ~ '^[0-9]+(\.[0-9]+)?$') THEN '经长缺失或非数字'
         WHEN jc::numeric <= 0 THEN '经长<=0'
         WHEN st IN ('备纱中','已排产','生产中','已关闭','关闭','生产完成') AND NOT in_pg
           THEN '状态排除（新单）：' || st
         ELSE '（放行，继续迁移）'
       END AS 归属,
       count(*) AS 明细行,
       count(*) FILTER (WHERE NOT in_pg) AS 其中PG尚无
  FROM s
 GROUP BY 1
 ORDER BY 2 DESC;

WITH s AS (
  SELECT DISTINCT upper(trim(d.idkey)) AS idkey
  FROM stg.stg_raw_x_customorderdetail d
  WHERE trim(coalesce(d.status,'')) IN ('已关闭','关闭','生产完成')
)
SELECT l.status AS 当前状态, count(*) AS 将被置CANCELLED
FROM public.xinlan_sales_order_line l
JOIN s ON s.idkey = upper(trim(l.source_detail_key))
WHERE l.status <> 'CANCELLED'
GROUP BY 1
ORDER BY 2 DESC;

WITH s AS (
  SELECT DISTINCT upper(trim(d.idkey)) AS idkey
  FROM stg.stg_raw_x_customorderdetail d
  WHERE trim(coalesce(d.status,'')) IN ('已关闭','关闭','生产完成')
), per_line AS (
  SELECT l.id,
         bool_or(b.id IS NOT NULL) AS has_batch,
         bool_or(b.id IS NOT NULL AND b.status NOT IN ('DONE','CANCELLED')) AS has_live_batch,
         count(DISTINCT t.id) AS tasks
  FROM public.xinlan_sales_order_line l
  JOIN s ON s.idkey = upper(trim(l.source_detail_key))
  LEFT JOIN public.xinlan_production_order po ON po.sales_order_line_id = l.id
  LEFT JOIN public.xinlan_production_batch b ON b.production_order_id = po.id
  LEFT JOIN public.xinlan_schedule_task t ON t.batch_id = b.id
  WHERE l.status <> 'CANCELLED'
  GROUP BY l.id
)
SELECT count(*) AS 将被置CANCELLED的明细,
       count(*) FILTER (WHERE NOT has_batch) AS 无批次_安全,
       count(*) FILTER (WHERE has_live_batch) AS 有活批次_会成死角,
       sum(tasks) AS 关联任务数
FROM per_line;
