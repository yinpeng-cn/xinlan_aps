-- ============================================================================
-- 043_xinlan_machine_batch_capacity_anchor.sql
-- 日期：2026-09-23   环境：192.168.16.188 / xinlan_auxiliary_schedule / public
-- 状态：**第 1 节已于 2026-09-23 19:15 执行到 public**（UPDATE 22，幂等复跑 UPDATE 0，
--        备份表 public.bak_machine_capacity_20260923 22 行，记录 工厂数据库\_043_044_exec.txt）；
--        第 2 节（mapping.max_batch_qty）仍注释未执行——它是单批上限，填米/日会弄错拆批。
-- 目的：让「产品 × 设备产能矩阵」的**标准产能**列出数（2026-09-23 用户口径：
--       「标准产能先按实际产能来写」= 不再区分理论米/日与锚定米/日，两值同取锚点）。
-- ----------------------------------------------------------------------------
-- 取数口（实测，逐条对过代码）
--   页面列        字段                                        出处
--   标准产能      xinlan_machine.batch_capacity              service.py:457 → p0-foundation.js:90
--   实际产能      xinlan_product_resource_mapping.max_batch_qty   service.py:448 → js:91
--   效率          mapping.efficiency_factor（现 367 行全 =1）      js:92
--   有效产能      前端算 实际产能 × 效率                          js:151
--   最小连续量    mapping.min_batch_qty                          js:93
--   单位后缀      machine.capacity_unit（NULL 时前端回落成「米」） js:94/152
--   现状：47 台机 batch_capacity 全 NULL、367 行 mapping 的 max/min_batch_qty 全 NULL
--   → 五列全显示 0（见 2026-09-23 截图）。
-- 影响面（重要，别混）
--   · xinlan_machine.batch_capacity **只被矩阵接口读**（全仓检索：equipment/model.py 定义 +
--     process_route/service.py 两处），排产/拆并缸都不读它 → 第 1 节是纯显示改动。
--   · mapping.max_batch_qty 会被 production_batch/service.py:1465 当 batch_capacity 用，
--     直接决定拆批尾批判定（service.py:438/531/549）→ 第 2 节默认注释掉，单独拍板。
-- 锚点值（用户 2026-09-23 给的单机日产量，口径=日有效 24 小时）
--   片染 21,168 米/日、束染 27,522 米/日、织造 1,400 米/日
--   覆盖 22 台：P1-P8（8）、S1/S2（2）、织造 3009/3010/3028/3030/3041/3056/3057/3062/
--               3093/3099/3100/3107（12）
--   不动的 13 台：浆染 J1/J2、分经 F1-F7、后整理 YS01-YS04 —— 无锚点、ERP 车速恒 0 或无实绩，
--               留 NULL 继续显示 0 米，等工厂给数。
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 0. 备份（先落盘再改；回滚只依赖这张表）
-- ----------------------------------------------------------------------------
DROP TABLE IF EXISTS public.bak_machine_capacity_20260923;
CREATE TABLE public.bak_machine_capacity_20260923 AS
SELECT id, tenant_id, machine_code, machine_name, machine_type,
       batch_capacity AS capacity_old, capacity_unit AS unit_old, updated_time
  FROM public.xinlan_machine
 WHERE machine_code IN ('P1','P2','P3','P4','P5','P6','P7','P8',
                        'S1','S2',
                        '3009','3010','3028','3030','3041','3056','3057','3062',
                        '3093','3099','3100','3107');

-- 期望 22 行；不是 22 就停下别往下跑
SELECT count(*) AS 备份行数, count(capacity_old) AS 其中原本有值 FROM public.bak_machine_capacity_20260923;

-- ----------------------------------------------------------------------------
-- 1. 标准产能（纯显示；一个事务，第 3 节看过再 COMMIT）
-- ----------------------------------------------------------------------------
BEGIN;

UPDATE public.xinlan_machine m
   SET batch_capacity = f.meters_per_day::numeric(18,3),
       capacity_unit  = '米/日',
       updated_time   = CURRENT_TIMESTAMP
  FROM (SELECT 'P1' AS code, 21168 AS meters_per_day, '片染' AS stage
        UNION ALL SELECT 'P2', 21168, '片染'
        UNION ALL SELECT 'P3', 21168, '片染'
        UNION ALL SELECT 'P4', 21168, '片染'
        UNION ALL SELECT 'P5', 21168, '片染'
        UNION ALL SELECT 'P6', 21168, '片染'
        UNION ALL SELECT 'P7', 21168, '片染'
        UNION ALL SELECT 'P8', 21168, '片染'
        UNION ALL SELECT 'S1', 27522, '束染'
        UNION ALL SELECT 'S2', 27522, '束染'
        UNION ALL SELECT '3009', 1400, '织造'
        UNION ALL SELECT '3010', 1400, '织造'
        UNION ALL SELECT '3028', 1400, '织造'
        UNION ALL SELECT '3030', 1400, '织造'
        UNION ALL SELECT '3041', 1400, '织造'
        UNION ALL SELECT '3056', 1400, '织造'
        UNION ALL SELECT '3057', 1400, '织造'
        UNION ALL SELECT '3062', 1400, '织造'
        UNION ALL SELECT '3093', 1400, '织造'
        UNION ALL SELECT '3099', 1400, '织造'
        UNION ALL SELECT '3100', 1400, '织造'
        UNION ALL SELECT '3107', 1400, '织造') f
 WHERE m.machine_code = f.code
   AND m.tenant_id = '1';

-- ----------------------------------------------------------------------------
-- 2. 实际产能（**默认注释：会改排产行为，需单独拍板**）
--    放开后：367 行里 22 台机 × 对应工序的映射行 max_batch_qty 被填成同一锚点值，
--    「实际产能 / 有效产能」两列出数（效率恒 100% → 有效 = 实际）。
--    代价：production_batch/service.py:1465 把 max_batch_qty 当拆批上限用，
--          织造 1,400 米/日 会把 4,000~27,000 米的织造任务判成「多批 + 尾批」，
--          合缸判定也随之打开（此前因全 NULL 恒 0）。
--    要放开就把下面整段取消注释；只想看标准产能则跳过本节。
-- ----------------------------------------------------------------------------
-- BEGIN;
-- UPDATE public.xinlan_product_resource_mapping m
--    SET max_batch_qty = f.meters_per_day::numeric(18,4),
--        source        = COALESCE(m.source, '') || '2026-09-23 单机日产量锚点（' || f.stage || '）',
--        updated_time  = CURRENT_TIMESTAMP
--   FROM (SELECT 'OP-101' AS operation_code, 'P1' AS code, 21168 AS meters_per_day, '片染' AS stage
--         -- … 与第 1 节同一张 VALUES 表，此处按 工序×机台 展开 …
--        ) f
--  WHERE m.resource_type = 'MACHINE'
--    AND m.status = 'ACTIVE'
--    AND m.resource_code = f.code
--    AND m.operation_id = (SELECT id FROM public.xinlan_operation WHERE operation_code = f.operation_code);
-- COMMIT;

-- ----------------------------------------------------------------------------
-- 3. 校验（COMMIT 前看这两段）
-- ----------------------------------------------------------------------------
SELECT mc.machine_type, mc.machine_code, mc.machine_name,
       mc.batch_capacity AS 标准产能, mc.capacity_unit AS 单位,
       count(*) AS 矩阵行数
  FROM public.xinlan_machine mc
  JOIN public.xinlan_product_resource_mapping m
    ON m.resource_code = mc.machine_code AND m.resource_type = 'MACHINE' AND m.status = 'ACTIVE'
 WHERE mc.batch_capacity IS NOT NULL
 GROUP BY 1,2,3,4,5 ORDER BY 1,2;

-- 期望：DYEING 10 台（P1-P8=21,168、S1/S2=27,522）、WEAVING 12 台（1,400）；
--       前端「标准产能」列 = 21,168 米/日 / 27,522 米/日 / 1,400 米/日。
SELECT count(*) AS 矩阵行数,
       count(mc.batch_capacity) AS 标准产能出数行
  FROM public.xinlan_product_resource_mapping m
  LEFT JOIN public.xinlan_machine mc
         ON mc.machine_code = m.resource_code AND mc.tenant_id = m.tenant_id
        AND m.resource_type = 'MACHINE'
 WHERE m.status = 'ACTIVE';
-- 期望 367 / 265（367 减去 J/F/YS 那 102 行无锚点）

-- ----------------------------------------------------------------------------
-- 4. 落库
-- ----------------------------------------------------------------------------
COMMIT;
-- ROLLBACK;

-- ----------------------------------------------------------------------------
-- 5. 回滚（已 COMMIT 后用）
-- ----------------------------------------------------------------------------
-- BEGIN;
-- UPDATE public.xinlan_machine m
--    SET batch_capacity = b.capacity_old,
--        capacity_unit  = b.unit_old,
--        updated_time   = b.updated_time
--   FROM public.bak_machine_capacity_20260923 b
--  WHERE m.id = b.id;
-- COMMIT;
-- 自检：SELECT count(*) FROM public.xinlan_machine WHERE batch_capacity IS NOT NULL;  -- 期望 0

-- ----------------------------------------------------------------------------
-- 6. 收尾（确认页面与排产都无误后再删）
-- ----------------------------------------------------------------------------
-- DROP TABLE IF EXISTS public.bak_machine_capacity_20260923;

-- ----------------------------------------------------------------------------
-- 7. 备注
--   · 后端不读 machine.batch_capacity 做排产，改完刷新页面即可，无需重启。
--   · 不会被 ETL 洗掉（已核对）：xinlan_machine 不在 21 段回写契约里（21_load_public.sql:17
--     注明「机台由 20_seed_machine.sql 直接写 public」），而 20 段的 ON CONFLICT DO UPDATE
--     只改 machine_name/workshop_id/machine_type/machine_model/priority_no（20_seed_machine.sql:119-125），
--     不含 batch_capacity/capacity_unit → 本脚本的值能留住。
--   · 织造 12 台一律 1,400 米/日（用户锚点）。若要按各台车速/纬密分档，
--     见 _capacity_35machines.txt 的 1,260~1,680 理论值，但那是理论值不是实际值。
-- ============================================================================
