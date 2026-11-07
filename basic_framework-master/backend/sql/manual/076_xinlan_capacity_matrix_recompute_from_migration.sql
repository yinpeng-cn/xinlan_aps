-- 076_xinlan_capacity_matrix_recompute_from_migration.sql
-- 产能矩阵重算：在 Oracle 数据迁移完成后于 PG 执行。
-- 规则：有有效实际数量+实际时间窗口时使用逐机台实绩；无实绩时回落标准产能。
-- ⚠ 2026-11-06 修正片染口径：计划生产时间 = PLANDATA，数量 = NOWPLAN（本次安排）。
--   JIHUASHIJIAN 不是计划生产时间（Oracle 里仅 20/100 有值、时分秒全 00:00，且与
--   2018 年计划的 FINISHTIME 完全不重叠，用它会算出 0 条有效窗口）。
--   产能矩阵的最终口径与逐台目标值见 077_xinlan_capacity_matrix_recompute.sql。
ALTER TABLE stg.stg_raw_x_craft_pianranplan
    ADD COLUMN IF NOT EXISTS jihuashijian timestamp(6);
ALTER TABLE stg.stg_raw_x_craft_pianranplan
    ADD COLUMN IF NOT EXISTS finishtime timestamp(6);

BEGIN;

ALTER TABLE public.xinlan_machine
    ADD COLUMN IF NOT EXISTS actual_capacity numeric(18,3);
ALTER TABLE public.xinlan_machine
    ADD COLUMN IF NOT EXISTS actual_capacity_source varchar(32);

-- 先按既有标准产能填充实际产能；没有实绩的设备因此明确采用标准估算。
-- ⚠ 不得覆盖 source='actual' 的行：本段已随 99 合体脚本每 10 分钟执行一次，
--   无守卫的整表回落会把 077 核定的人工实绩冲成标准值（2026-11-06 实测）。
UPDATE public.xinlan_machine
   SET actual_capacity = batch_capacity,
       actual_capacity_source = CASE WHEN batch_capacity IS NULL THEN 'missing' ELSE 'standard_fallback' END,
       updated_time = CURRENT_TIMESTAMP
 WHERE tenant_id = '1'
   AND batch_capacity IS NOT NULL
   AND actual_capacity_source IS DISTINCT FROM 'actual'
   AND (actual_capacity IS DISTINCT FROM batch_capacity
        OR actual_capacity_source IS DISTINCT FROM 'standard_fallback');

-- 1.1 兜底：这 5 台织机的成对时间记录方向相反，修正方向后没有任何可用窗口，
--     但它们的 actual_capacity_source 还是上一轮算出的 'actual'，上面的通用回落
--     不会碰它们，会把「长度 ÷ 等轴停机」的假实绩一直留在库里。
--     按标准产能回落，等源表补出正确的上轴/了机对之后，下面的 actuals 会再覆盖成 'actual'。
UPDATE public.xinlan_machine
   SET actual_capacity = batch_capacity,
       actual_capacity_source = 'standard_fallback',
       updated_time = CURRENT_TIMESTAMP
 WHERE tenant_id = '1'
   AND machine_type = 'WEAVING'
   AND machine_code IN ('3009', '3030', '3056', '3057', '3099')
   AND actual_capacity_source = 'actual'
   AND batch_capacity IS NOT NULL
   AND (actual_capacity IS DISTINCT FROM batch_capacity
        OR actual_capacity_source IS DISTINCT FROM 'standard_fallback');

WITH piece_batch AS (
    -- 数量取头表 NOWPLAN（本次安排，米）；窗口 PLANDATA（计划生产时间）→ FINISHTIME
    -- （染色完成时间）。2018 年的历史计划没有明细行，按明细求和恒为 0。
    SELECT upper(trim(p.jitai)) AS machine_code,
           sum(p.nowplan)       AS qty,
           sum(EXTRACT(EPOCH FROM (p.finishtime - p.plandata)) / 3600.0) AS hours
      FROM stg.stg_raw_x_craft_pianranplan p
     WHERE nullif(trim(p.jitai), '') IS NOT NULL
       AND p.plandata IS NOT NULL
       AND p.finishtime IS NOT NULL
       AND p.finishtime > p.plandata
       AND p.nowplan > 0
     GROUP BY upper(trim(p.jitai))
),
piece_actual AS (
    SELECT machine_code,
           sum(qty) / NULLIF(sum(hours), 0) * 24 AS meters_per_day
      FROM piece_batch
     WHERE qty > 0
     GROUP BY machine_code
),
dye_batch AS (
    -- NOWPLAN 是「已染/计划」复合串（如 '6034/12066'，VARCHAR2），取 '/' 前段；
    -- 窗口 PLANDATA（计划生产时间）→ FINISHTIME（完成时间）。
    -- 先按行算出数量再过滤 0 值行，避免 NOWPLAN='0' 的行只把时间窗算进分母。
    SELECT machine_code,
           sum(qty)   AS qty,
           sum(hours) AS hours
      FROM (
        SELECT upper(trim(p.jitai)) AS machine_code,
               CASE WHEN trim(split_part(coalesce(p.nowplan, ''), '/', 1)) ~ '^[0-9]+(\.[0-9]+)?$'
                    THEN trim(split_part(p.nowplan, '/', 1))::numeric
                    ELSE 0 END AS qty,
               EXTRACT(EPOCH FROM (p.finishtime - p.plandata)) / 3600.0 AS hours
          FROM stg.stg_raw_x_craft_shuranplan p
         WHERE nullif(trim(p.jitai), '') IS NOT NULL
           AND p.plandata IS NOT NULL
           AND p.finishtime IS NOT NULL
           AND p.finishtime > p.plandata
      ) x
     WHERE qty > 0
     GROUP BY machine_code
),
dye_actual AS (
    SELECT machine_code,
           sum(qty) / NULLIF(sum(hours), 0) * 24 AS meters_per_day
      FROM dye_batch
     GROUP BY machine_code
),
warping_batch AS (
    SELECT DISTINCT ON (d.idkey)
           upper(trim(d.fenjingjitai)) AS machine_code,
           d.fenjingchangdu AS qty,
           d.fenjingriji AS started_at,
           d.fenjingjieshu AS finished_at
      FROM stg.stg_raw_x_craft_shuranplandetail d
     WHERE nullif(trim(d.fenjingjitai), '') IS NOT NULL
       AND d.fenjingchangdu > 0
       AND d.fenjingriji IS NOT NULL
       AND d.fenjingjieshu IS NOT NULL
       AND d.fenjingjieshu > d.fenjingriji
     ORDER BY d.idkey
),
warping_actual AS (
    SELECT machine_code,
           sum(qty) / NULLIF(sum(EXTRACT(EPOCH FROM (finished_at - started_at)) / 3600), 0) * 24 AS meters_per_day
      FROM warping_batch
     GROUP BY machine_code
),
loom_batch AS (
    -- 织造窗口 = 上轴(SHANGZHOUSHIJIAN) → 了机(LIAOJISHIJIAN)。
    -- ⚠ 2026-11-07 修正方向：旧写法把了机当开始、上轴当结束，配 WHERE 上轴 > 了机，
    --   实际算的是「等轴停机」时长（负值取绝对值），5 台机被压到标准的 1/4。
    --   源表里成对记录是反的（27 行中 5 行上轴晚于了机 3~6 天、0 行正常），
    --   所以正确方向必然是 0 行，这 5 台由下面的兜底改回 standard_fallback。
    SELECT DISTINCT ON (k.id)
           upper(trim(k.zhijihao)) AS machine_code,
           k.length AS qty,
           k.shangzhoushijian AS started_at,
           k.liaojishijian AS finished_at
      FROM stg.stg_raw_x_zhizaozhizhougongyika k
     WHERE nullif(trim(k.zhijihao), '') IS NOT NULL
       AND k.length > 0
       AND k.liaojishijian IS NOT NULL
       AND k.shangzhoushijian IS NOT NULL
       AND k.liaojishijian > k.shangzhoushijian
     ORDER BY k.id
),
loom_actual AS (
    SELECT machine_code,
           sum(qty) / NULLIF(sum(EXTRACT(EPOCH FROM (finished_at - started_at)) / 3600), 0) * 24 AS meters_per_day
      FROM loom_batch
     GROUP BY machine_code
),
actuals AS (
    SELECT * FROM piece_actual
    UNION ALL SELECT * FROM dye_actual
    UNION ALL SELECT * FROM warping_actual
    UNION ALL SELECT * FROM loom_actual
)
UPDATE public.xinlan_machine m
   SET actual_capacity = round(a.meters_per_day::numeric, 3),
       actual_capacity_source = 'actual',
       updated_time = CURRENT_TIMESTAMP
  FROM actuals a
 WHERE m.tenant_id = '1'
   AND upper(trim(m.machine_code)) = a.machine_code
   AND a.meters_per_day > 0;

-- 产能矩阵接口中的有效产能继续使用“实际产能 × 映射效率系数”。
-- efficiency_factor 仍是产品×工序×设备的业务系数，默认 1；历史实绩本身不再重复乘统一开动率。
COMMENT ON COLUMN public.xinlan_machine.actual_capacity IS
    '实际日产能（米/日）：迁移后按有效实际数量/实际时间窗口计算；无有效实绩时回落标准产能，回落值属于标准估算。';
COMMENT ON COLUMN public.xinlan_machine.actual_capacity_source IS
    '产能来源：actual=有效Oracle实绩；standard_fallback=无有效实绩时采用标准产能；missing=两者都缺失。';

COMMIT;

-- 复核：actual_capacity=标准产能表示该机台本批次没有有效实绩，不能与真实实绩混淆。
SELECT machine_code, batch_capacity AS standard_capacity,
       actual_capacity,
       actual_capacity_source AS capacity_source
  FROM public.xinlan_machine
 WHERE tenant_id = '1'
 ORDER BY machine_type, machine_code;
