-- ============================================================================
-- 077_xinlan_capacity_matrix_recompute.sql
-- 日期：2026-11-06
-- 目标：dev 192.168.16.188 已执行；164 / 188 重放用（要求代码已含 process_route
--       「有效产能 = COALESCE(实际,标准) × efficiency_factor」的读取口径）
-- ----------------------------------------------------------------------------
-- 口径（用户 2026-11-06 确认）
--   标准产能 >= 实际产能 >= 有效产能 >> 最小连续量
--   有效产能由接口计算（实际 × 效率系数），本脚本只落 标准 / 实际 / 最小连续量。
--   效率系数保持默认 1.0（DDL 默认），不在本脚本内调整。
--
-- 实绩算法（本地 Oracle ERPUSER 切片，2026-11-06 实算；逐台值见第 2/3 节）
--   · 片染：数量 = X_CRAFT_PIANRANPLAN.NOWPLAN（本次安排，米）
--           窗口 = PLANDATA（计划生产时间）→ FINISHTIME（染色完成时间）
--           ⚠ 起点不能用 JIHUASHIJIAN：该列只有 20/100 有值（种子行、日期全 00:00），
--             与 23 条有 FINISHTIME 的 2018 年计划完全不重叠，算出来恒 0。
--   · 束染：NOWPLAN 是「已染/计划」复合串（如 '6034/12066'），取 '/' 前段
--           窗口 = SHURANSHIJIAN → SHURANJIESHU
--   · 分经：FENJINGCHANGDU ÷ (FENJINGJIESHU − FENJINGRIJI) × 24
--   · 织造：LENGTH ÷ (LIAOJISHIJIAN − SHANGZHOUSHIJIAN) × 24，仅取了机晚于上轴
--           标准 = CHESU ÷ (WEIMI × 10) × 1440（转速 × 24h ÷ 每米纬密）
--   · 无有效窗口的机台：实际 := 标准，来源标 standard_fallback（不把标准冒充实绩）
--   · 最小连续量：2026-11-07 起按各机台真实产能折算一个班次（12 小时）产量，
--     钳到单批上限（详见 079）；原先的「2 小时有效产能封顶」已废弃（只在超标时
--     下调，导致织造出现 33.58 米/批、同工序 434~1375 参差）
--
-- 影响面
--   · machine.batch_capacity / actual_capacity 只被产能矩阵接口读（显示用）
--   · 排产时长按 actual_capacity（无则 batch_capacity）× efficiency_factor 折算
--   · min_batch_qty 供矩阵展示，并在排产里作候选设备选机的软惩罚项
--     （schedule/service.py 的 capacity_weight 段：连续量越小罚越大，不构成硬约束）
--
-- 幂等
--   · 标准产能只补空值，不覆盖已有值（已有值来自 047，同为 Oracle 反算口径）
--   · 备份表已存在则不重写快照（保留首次改动前状态）
--   · 全部 UPDATE 带 IS DISTINCT FROM 守卫，重复执行第二次 0 行
-- 回滚：见文末第 6 节
-- ============================================================================

\set ON_ERROR_STOP on

BEGIN;

-- ----------------------------------------------------------------------------
-- 1. 备份（先落盘；已存在则保留首次快照）
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.bak_machine_capacity_077 (
    id                      bigint PRIMARY KEY,
    machine_code            varchar(64),
    batch_capacity          numeric(18,3),
    actual_capacity         numeric(18,3),
    actual_capacity_source  varchar(32),
    bak_at                  timestamptz NOT NULL DEFAULT now()
);

INSERT INTO public.bak_machine_capacity_077
       (id, machine_code, batch_capacity, actual_capacity, actual_capacity_source)
SELECT id, machine_code, batch_capacity, actual_capacity, actual_capacity_source
  FROM public.xinlan_machine
 WHERE machine_code IN (
    'P1','P2','P3','P4','P5','P6','P7','P8','S1','S2','J1','J2',
    'F1','F2','F3','F4','F5','F6','F7',
    '018','151','169','195','211','3009','3010','3028','3030','3041','3056',
    '3057','3062','3093','3099','3100','3107','5027','5106','5128','5183','5194',
    '5213','5401','5402','5403','5404','5405','5406','5407','5408','5409','5410',
    '5501','5502','5503','5504','5505','5506','5507','5508','5509','5510'
 )
ON CONFLICT (id) DO NOTHING;

CREATE TABLE IF NOT EXISTS public.bak_prm_minbatch_077 (
    id             bigint PRIMARY KEY,
    resource_code  varchar(64),
    operation_id   bigint,
    min_batch_qty  numeric(18,4),
    bak_at         timestamptz NOT NULL DEFAULT now()
);

INSERT INTO public.bak_prm_minbatch_077
       (id, resource_code, operation_id, min_batch_qty)
SELECT r.id, r.resource_code, r.operation_id, r.min_batch_qty
  FROM public.xinlan_product_resource_mapping r
  JOIN public.xinlan_operation o ON o.id = r.operation_id
  JOIN public.xinlan_machine m ON m.tenant_id = r.tenant_id AND m.machine_code = r.resource_code
 WHERE r.tenant_id = '1'
   AND r.status = 'ACTIVE'
   AND r.resource_type = 'MACHINE'
   AND o.operation_code IN ('OP-101', 'OP-102', 'OP-001')
   AND COALESCE(m.actual_capacity, m.batch_capacity) IS NOT NULL
   AND r.min_batch_qty IS DISTINCT FROM LEAST(
           round(COALESCE(m.actual_capacity, m.batch_capacity) * COALESCE(r.efficiency_factor, 1) / 2.0, 0),
           COALESCE(r.max_batch_qty,
                    round(COALESCE(m.actual_capacity, m.batch_capacity) * COALESCE(r.efficiency_factor, 1) / 2.0, 0)))
ON CONFLICT (id) DO NOTHING;

-- ----------------------------------------------------------------------------
-- 2. 标准产能（只补空值；全部为 Oracle 反算值）
--    片染 P1–P8 = 28 米/分 × 1440；束染 S1/S2 = 车速 × 1440；
--    分经 F1–F7 = 300 米/分 × 1440；织造逐台 = 车速 ÷ (纬密 × 10) × 1440
-- ----------------------------------------------------------------------------
WITH tgt(machine_code, std_new) AS (
    VALUES
    ('P1', 40320), ('P2', 40320), ('P3', 40320), ('P4', 40320),
    ('P5', 40320), ('P6', 40320), ('P7', 40320), ('P8', 40320),
    ('S1', 37526), ('S2', 37613),
    ('J1', 89280), ('J2', 87221),
    ('F1', 432000), ('F2', 432000), ('F3', 432000), ('F4', 432000),
    ('F5', 432000), ('F6', 432000), ('F7', 432000),
    ('018', 1351.8), ('151', 969.2), ('169', 1162.1), ('195', 969.2), ('211', 1162.1),
    ('3009', 1680), ('3010', 1680), ('3028', 1260), ('3030', 1427), ('3041', 1680),
    ('3056', 1367), ('3057', 1680), ('3062', 1680), ('3093', 1260), ('3099', 1367),
    ('3100', 1680), ('3107', 1260),
    ('5027', 1528.2), ('5106', 1528.2), ('5128', 1528.2), ('5183', 1528.2), ('5194', 1528.2),
    ('5213', 1872),
    ('5401', 2210.2), ('5402', 2009.3), ('5403', 2009.3), ('5404', 2009.3), ('5405', 2009.3),
    ('5406', 1875.3), ('5407', 1875.3), ('5408', 1875.3), ('5409', 1875.3), ('5410', 1875.3),
    ('5501', 2009.3), ('5502', 2009.3), ('5503', 2009.3), ('5504', 2009.3), ('5505', 2009.3),
    ('5506', 1875.3), ('5507', 1875.3), ('5508', 1875.3), ('5509', 1875.3), ('5510', 1875.3)
)
UPDATE public.xinlan_machine m
   SET batch_capacity = tgt.std_new,
       updated_time   = now()
  FROM tgt
 WHERE m.machine_code = tgt.machine_code
   AND (m.batch_capacity IS NULL OR m.batch_capacity <= 0);

-- 单位补齐：31 台织造有产能但 capacity_unit 为空（5401–5510 全部 + 018…5213）
UPDATE public.xinlan_machine
   SET capacity_unit = '米/日',
       updated_time  = now()
 WHERE machine_type = 'WEAVING'
   AND capacity_unit IS NULL
   AND batch_capacity > 0;

-- ----------------------------------------------------------------------------
-- 3. 实际产能
-- ----------------------------------------------------------------------------

-- 3.1 有有效实绩窗口的机台（13 台；F1 的既有实绩更大，按「不降级」保留）
WITH tgt(machine_code, act_new) AS (
    VALUES
    ('P1',  5580.893),
    ('P2',  5217.458),
    ('P3',  6819.048),
    ('P4', 13653.762),
    ('S1', 14691.039),
    ('S2',  9059.921),
    ('F1', 259324.900),
    ('F2', 108111.119),
    ('F3',  55230.036),
    ('F4', 106164.877),
    ('F5', 209081.110),
    ('F6', 139189.128),
    ('F7', 209806.366)
)
UPDATE public.xinlan_machine m
   SET actual_capacity = CASE
           WHEN m.actual_capacity_source = 'actual' AND m.actual_capacity > 0
                THEN LEAST(m.actual_capacity, COALESCE(NULLIF(m.batch_capacity, 0), m.actual_capacity))
           ELSE LEAST(tgt.act_new, COALESCE(NULLIF(m.batch_capacity, 0), tgt.act_new))
       END,
       actual_capacity_source = 'actual',
       updated_time           = now()
  FROM tgt
 WHERE m.machine_code = tgt.machine_code
   AND m.actual_capacity IS DISTINCT FROM CASE
           WHEN m.actual_capacity_source = 'actual' AND m.actual_capacity > 0
                THEN LEAST(m.actual_capacity, COALESCE(NULLIF(m.batch_capacity, 0), m.actual_capacity))
           ELSE LEAST(tgt.act_new, COALESCE(NULLIF(m.batch_capacity, 0), tgt.act_new))
       END;

-- 3.2 无有效窗口的机台（含全部 31 台织造）：实际 := 标准，来源标 standard_fallback
--     既有来源为 actual 的行不覆盖（本地切片拿不到 2018 年织造了机/上轴成对记录，
--     这部分实绩来自迁移期，保留原值不降级）
UPDATE public.xinlan_machine m
   SET actual_capacity        = m.batch_capacity,
       actual_capacity_source = 'standard_fallback',
       updated_time           = now()
 WHERE m.batch_capacity > 0
   AND m.machine_code IN (
    'P1','P2','P3','P4','P5','P6','P7','P8','S1','S2','J1','J2',
    'F1','F2','F3','F4','F5','F6','F7',
    '018','151','169','195','211','3009','3010','3028','3030','3041','3056',
    '3057','3062','3093','3099','3100','3107','5027','5106','5128','5183','5194',
    '5213','5401','5402','5403','5404','5405','5406','5407','5408','5409','5410',
    '5501','5502','5503','5504','5505','5506','5507','5508','5509','5510'
   )
   AND (m.actual_capacity_source IS DISTINCT FROM 'actual' OR m.actual_capacity IS NULL)
   AND (m.actual_capacity IS DISTINCT FROM m.batch_capacity
        OR m.actual_capacity_source IS DISTINCT FROM 'standard_fallback');

-- ----------------------------------------------------------------------------
-- 4. 最小连续量：按各机台真实产能折算一个班次（12 小时）产量，钳到单批上限
--    （2026-11-07；详见 079）
-- ----------------------------------------------------------------------------
UPDATE public.xinlan_product_resource_mapping r
   SET min_batch_qty = LEAST(
           round(COALESCE(m.actual_capacity, m.batch_capacity) * COALESCE(r.efficiency_factor, 1) / 2.0, 0),
           COALESCE(r.max_batch_qty,
                    round(COALESCE(m.actual_capacity, m.batch_capacity) * COALESCE(r.efficiency_factor, 1) / 2.0, 0))),
       updated_time  = now()
  FROM public.xinlan_operation o,
       public.xinlan_machine m
 WHERE r.operation_id = o.id
   AND m.tenant_id = r.tenant_id
   AND m.machine_code = r.resource_code
   AND o.operation_code IN ('OP-101', 'OP-102', 'OP-001')
   AND COALESCE(m.actual_capacity, m.batch_capacity) IS NOT NULL
   AND r.tenant_id = '1'
   AND r.status = 'ACTIVE'
   AND r.resource_type = 'MACHINE'
   AND r.min_batch_qty IS DISTINCT FROM LEAST(
           round(COALESCE(m.actual_capacity, m.batch_capacity) * COALESCE(r.efficiency_factor, 1) / 2.0, 0),
           COALESCE(r.max_batch_qty,
                    round(COALESCE(m.actual_capacity, m.batch_capacity) * COALESCE(r.efficiency_factor, 1) / 2.0, 0)));

COMMIT;

-- ----------------------------------------------------------------------------
-- 5. 复核（期望：五列全 0 / 51 行）
-- ----------------------------------------------------------------------------
WITH grp AS (
    SELECT COALESCE(NULLIF(btrim(p.product_category), ''), btrim(p.product_code)) AS grp,
           o.operation_name,
           m.machine_code,
           min(r.min_batch_qty) AS minq,
           m.batch_capacity     AS std,
           m.actual_capacity    AS act,
           avg(COALESCE(NULLIF(m.actual_capacity, 0), NULLIF(m.batch_capacity, 0))
               * COALESCE(r.efficiency_factor, 1)) AS eff_cap
      FROM public.xinlan_product_resource_mapping r
      JOIN public.xinlan_product p   ON p.id = r.product_id  AND p.tenant_id = r.tenant_id
      JOIN public.xinlan_operation o ON o.id = r.operation_id AND o.tenant_id = r.tenant_id
      JOIN public.xinlan_machine m   ON m.tenant_id = r.tenant_id AND m.machine_code = r.resource_code
     WHERE r.status = 'ACTIVE'
       AND r.resource_type = 'MACHINE'
       AND NULLIF(btrim(p.product_category), '') IS NOT NULL
     GROUP BY 1, 2, 3, 5, 6
)
SELECT count(*)                                                        AS 矩阵行数,
       count(*) FILTER (WHERE std IS NULL OR std <= 0)                 AS 无标准,
       count(*) FILTER (WHERE act IS NULL OR act <= 0)                 AS 无实际,
       count(*) FILTER (WHERE std < act)                               AS 标准小于实际,
       count(*) FILTER (WHERE eff_cap > act + 1e-6)                    AS 有效大于实际,
       count(*) FILTER (WHERE minq >= eff_cap)                         AS 最小连续量大于等于有效,
       count(*) FILTER (WHERE minq > eff_cap / 2)                      AS 最小连续量超过有效一半
  FROM grp;

-- 逐工序分布（人工看一眼是否合理）
SELECT o.operation_name                                  AS 工序,
       count(*)                                          AS 映射行数,
       min(r.min_batch_qty)                              AS 最小连续量_最小,
       max(r.min_batch_qty)                              AS 最小连续量_最大,
       round(min(m.actual_capacity), 1)                   AS 实际产能_最小,
       round(max(m.actual_capacity), 1)                   AS 实际产能_最大
  FROM public.xinlan_product_resource_mapping r
  JOIN public.xinlan_product p   ON p.id = r.product_id  AND p.tenant_id = r.tenant_id
  JOIN public.xinlan_operation o ON o.id = r.operation_id AND o.tenant_id = r.tenant_id
  JOIN public.xinlan_machine m   ON m.tenant_id = r.tenant_id AND m.machine_code = r.resource_code
 WHERE r.status = 'ACTIVE'
   AND r.resource_type = 'MACHINE'
   AND NULLIF(btrim(p.product_category), '') IS NOT NULL
 GROUP BY 1
 ORDER BY 1;

-- ----------------------------------------------------------------------------
-- 6. 回滚（按需取消注释；恢复 077 执行前状态）
-- ----------------------------------------------------------------------------
-- BEGIN;
-- UPDATE public.xinlan_machine m
--    SET batch_capacity = b.batch_capacity,
--        actual_capacity = b.actual_capacity,
--        actual_capacity_source = b.actual_capacity_source,
--        updated_time = now()
--   FROM public.bak_machine_capacity_077 b
--  WHERE m.id = b.id;
-- UPDATE public.xinlan_product_resource_mapping r
--    SET min_batch_qty = b.min_batch_qty
--   FROM public.bak_prm_minbatch_077 b
--  WHERE r.id = b.id;
-- COMMIT;
