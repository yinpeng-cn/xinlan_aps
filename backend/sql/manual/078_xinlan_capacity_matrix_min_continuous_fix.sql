-- 078_xinlan_capacity_matrix_min_continuous_fix.sql
-- ⚠ 2026-11-07 起本文件第 3 节（按工序固定值 2,000 / 2,000 / 1,200）已被
--   079_xinlan_capacity_matrix_min_continuous_from_capacity.sql 取代：
--   最小连续量改为「各机台有效产能 × 12 小时（一个班次）」逐台算出。
--   本文件保留用于第 1 节（织造实际产能回落）与第 2 节（片染单批上限 6,773）；
--   单独重放第 3 节会把逐台值再抹成固定 2,000，重放顺序须 078 → 079。
-- 产能矩阵两项修正（2026-11-07）：
--   ① 织造实际产能：5 台织机的 LIAOJISHIJIAN/SHANGZHOUSHIJIAN 在源表里方向相反
--      （上轴时间晚于了机时间 3~6 天），旧 CTE 把它们当成「运行时长」取绝对值，
--      算成 等轴停机 时长，实际产能被压到标准的 1/4（3009 402.956 / 3030 771.300 /
--      3056 956.141 / 3057 751.188 / 3099 569.090）。这 5 台无任何可用成对时间窗，
--      回落到标准产能并标注 standard_fallback。
--      正确方向的窗口在 stg 里行数为 0（27 行中 5 行是反的、0 行是正的），
--      因此 076 / 内联 99 的织造 CTE 同步改为「了机晚于上轴」，算不出就回落。
--   ② 最小连续量：旧规则是「超过 2 小时有效产能的收敛到 2 小时」（只降不升），
--      导致织造出现 33.58 米/批这种没有业务含义的值，且同一工序内 434~1375 参差。
--      改为按工序拍板值（对齐高保真原型的量级：片染/束染 千位量级、织造 千位量级），
--      并钳到单批上限以保证 min <= max。
--      片染单批上限原为 1,375 米，低于一缸米数，钳位后最小连续量只能到 1,375；
--      按 047 实测口径（计划 LENGTH ÷ 计划总缸数、按 waijid 去重、n=2361）上调到 6,773。
--      副作用：production_batch 拆批上限 = 该产品全部工序 MIN(max_batch_qty)，
--      20 个含片染的产品由 1,375 变为 6,756/6,773（纯片染路线）或保持其它工序更小值。
--
-- 幂等：三条 UPDATE 均带 IS DISTINCT FROM 守卫，重放 0 行。
-- 备份：public.bak_machine_capacity_20261107 / public.bak_prm_batchqty_20261107

BEGIN;

CREATE TABLE IF NOT EXISTS public.bak_machine_capacity_20261107 AS
SELECT tenant_id, machine_code, machine_type, batch_capacity, actual_capacity,
       actual_capacity_source, capacity_unit, now() AS bak_at
  FROM public.xinlan_machine
 WHERE tenant_id = '1';

CREATE TABLE IF NOT EXISTS public.bak_prm_batchqty_20261107 AS
SELECT id, tenant_id, product_id, operation_id, resource_type, resource_code,
       min_batch_qty, max_batch_qty, efficiency_factor, status, now() AS bak_at
  FROM public.xinlan_product_resource_mapping
 WHERE tenant_id = '1';

-- ----------------------------------------------------------------------------
-- 1. 织造实际产能回落（5 台源数据方向相反的机台）
-- ----------------------------------------------------------------------------
UPDATE public.xinlan_machine m
   SET actual_capacity        = m.batch_capacity,
       actual_capacity_source = 'standard_fallback',
       updated_time           = CURRENT_TIMESTAMP
 WHERE m.tenant_id = '1'
   AND m.machine_type = 'WEAVING'
   AND m.machine_code IN ('3009', '3030', '3056', '3057', '3099')
   AND m.batch_capacity IS NOT NULL
   AND (m.actual_capacity IS DISTINCT FROM m.batch_capacity
        OR m.actual_capacity_source IS DISTINCT FROM 'standard_fallback');
-- 首次 5 行 / 重放 0 行

-- ----------------------------------------------------------------------------
-- 2. 片染单批上限：1,375 -> 6,773（一缸米数，047 同源口径）
-- ----------------------------------------------------------------------------
UPDATE public.xinlan_product_resource_mapping r
   SET max_batch_qty = 6773,
       updated_time  = CURRENT_TIMESTAMP
  FROM public.xinlan_operation o
 WHERE r.operation_id = o.id
   AND r.tenant_id = '1'
   AND r.status = 'ACTIVE'
   AND r.resource_type = 'MACHINE'
   AND o.operation_code = 'OP-101'
   AND r.max_batch_qty IS DISTINCT FROM 6773;
-- 首次 160 行 / 重放 0 行

-- ----------------------------------------------------------------------------
-- 3. 最小连续量：按工序拍板值，钳到单批上限
-- ----------------------------------------------------------------------------
UPDATE public.xinlan_product_resource_mapping r
   SET min_batch_qty = LEAST(v.qty, COALESCE(r.max_batch_qty, v.qty)),
       updated_time  = CURRENT_TIMESTAMP
  FROM public.xinlan_operation o,
       (VALUES ('OP-101', 2000::numeric),   -- 片染：2,000 米/批（约 8~9 小时产量）
               ('OP-102', 2000::numeric),   -- 束染：2,000 米/批
               ('OP-001', 1200::numeric))   -- 织造：一轴 1,200 米
       AS v(operation_code, qty)
 WHERE r.operation_id = o.id
   AND o.operation_code = v.operation_code
   AND r.tenant_id = '1'
   AND r.status = 'ACTIVE'
   AND r.resource_type = 'MACHINE'
   AND r.min_batch_qty IS DISTINCT FROM LEAST(v.qty, COALESCE(r.max_batch_qty, v.qty));
-- 首次 850 行（片染 160 + 束染 26 + 织造 664）/ 重放 0 行

COMMIT;

-- ----------------------------------------------------------------------------
-- 4. 复核
-- ----------------------------------------------------------------------------
-- 4.1 min <= max 违例数（期望 0）
SELECT count(*) AS min_gt_max
  FROM public.xinlan_product_resource_mapping
 WHERE tenant_id = '1' AND status = 'ACTIVE' AND resource_type = 'MACHINE'
   AND min_batch_qty IS NOT NULL AND max_batch_qty IS NOT NULL
   AND min_batch_qty > max_batch_qty;

-- 4.2 按工序看量级
SELECT o.operation_code,
       count(*)                        AS rows,
       min(r.min_batch_qty)            AS min_batch_min,
       max(r.min_batch_qty)            AS min_batch_max,
       min(r.max_batch_qty)            AS max_batch_min,
       max(r.max_batch_qty)            AS max_batch_max
  FROM public.xinlan_product_resource_mapping r
  JOIN public.xinlan_operation o ON o.id = r.operation_id
 WHERE r.tenant_id = '1' AND r.status = 'ACTIVE' AND r.resource_type = 'MACHINE'
 GROUP BY o.operation_code
 ORDER BY o.operation_code;

-- 4.3 织造实际产能（期望 5 台 = 标准产能且来源 standard_fallback）
SELECT machine_code, batch_capacity, actual_capacity, actual_capacity_source
  FROM public.xinlan_machine
 WHERE tenant_id = '1' AND machine_type = 'WEAVING'
 ORDER BY machine_code;

-- ----------------------------------------------------------------------------
-- 回滚（按需取消注释逐条执行）
-- ----------------------------------------------------------------------------
-- UPDATE public.xinlan_machine m
--    SET actual_capacity = b.actual_capacity,
--        actual_capacity_source = b.actual_capacity_source,
--        updated_time = CURRENT_TIMESTAMP
--   FROM public.bak_machine_capacity_20261107 b
--  WHERE m.tenant_id = b.tenant_id AND m.machine_code = b.machine_code;
--
-- UPDATE public.xinlan_product_resource_mapping r
--    SET min_batch_qty = b.min_batch_qty,
--        max_batch_qty = b.max_batch_qty,
--        updated_time = CURRENT_TIMESTAMP
--   FROM public.bak_prm_batchqty_20261107 b
--  WHERE r.id = b.id;
