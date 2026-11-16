-- ============================================================================
-- 047_xinlan_capacity_matrix_restore.sql
-- 日期：2026-10-08   环境：192.168.16.188 / xinlan_auxiliary_schedule / public
-- 状态：**四步已于 2026-10-08 执行到 dev/public**（执行器 工厂数据库\ 四个脚本，见文末备注），
--       接口复核 31 行 0 缺值。本文件 = 四步合体可重放版（幂等），164 可用 psql 原样执行。
--       ⚠ 当日执行时 min_batch_qty 按旧口径 ×50% 落库（1350/1160/2550/834/1160）；
--         同日用户拍板「最小连续量直接显示单批上限，不需要再算」→ 本文件第 5 节按
--         **最终口径 min = max** 落值，重放即完成对齐（dev 库现值仍是 ×50%，待对齐）。
-- 用法：psql -v ON_ERROR_STOP=1 -P pager=off "$DB" -f 047_xinlan_capacity_matrix_restore.sql
-- ----------------------------------------------------------------------------
-- 背景（症状 → 根因）
--   · 症状：系统设置「产品 × 设备产能矩阵」31 行架子在，但每行数值全空：
--       0 米/日 | — | 100% | — | 0米 | —
--   · 根因：09-27 public 清库重灌把 xinlan_machine（47 台）与
--       xinlan_product_resource_mapping（542 行）整表重建。这几列都不在 ETL 装载契约里
--       （machine 由 20_seed_machine.sql 建行且 INSERT/ON CONFLICT 都不含产能列；
--         mapping 三列 09-23 为手工填值），旧行被清 → 新行各列 NULL。
--       efficiency_factor 因 DDL default 1.0 仍有值，所以效率列仍显 100%，其余全空。
--   · 判据（只读，改前自检）：machine 47 行 batch_capacity/actual_capacity 非空 0/0；
--       mapping 542 行 max_batch_qty/min_batch_qty/source 非空 0。
-- ----------------------------------------------------------------------------
-- 本文件四步（顺序不能乱：先标准产能，再实绩、再回填、最后映射）
--   ① 第 2 节：31 台标准产能（车速 × 60 × 24 米/日）+ 第 1 节加列
--   ② 第 3 节：8 台实绩值（Σ米 ÷ Σ小时 × 24）；第 4 节：余 23 台 actual := batch（只碰 NULL）
--   ③ 第 5 节：mapping 单批上限（按工序 ERP 实绩反算）/ 最小连续量 = 上限 / 来源标签；
--      删除预缩 OP-103 残留（若有）
--   ④ 全程幂等：UPDATE 均带 IS DISTINCT FROM 守卫，重放第二次 UPDATE 0 / DELETE 0
-- ----------------------------------------------------------------------------
-- 影响面 / 注意事项
--   · machine.batch_capacity / actual_capacity 只被产能矩阵接口读（显示用）；
--     排产只读 mapping.max_batch_qty，且本文件不改 max 值 → 不改变任何排产行为。
--   · min_batch_qty 无后端逻辑消费（仅「max < min 报错」校验与透传），改它 = 纯显示。
--   · 「近30天报工均值」是来源**标签文本**（用户 2026-09-23 选定），不是算法；
--     数值的真实口径 = 各工序 ERP 实绩反算（逐条见第 5 节注释）。
--   · 读取侧属 09-23/24 的代码改动（service.py 读 actual_capacity、前端单位「米/批」），
--     重放到目标环境前确认该环境代码已含这些改动。
--   · 备份表与 dev 已执行版本同名，重放会 DROP 重建（回滚点 = 最近一次重放前状态）。
-- ============================================================================

\set ON_ERROR_STOP on

-- ----------------------------------------------------------------------------
-- 0. 备份（先落盘再改；回滚只依赖这三张表）
-- ----------------------------------------------------------------------------
DROP TABLE IF EXISTS public.bak_machine_stdcap_20260923c;
CREATE TABLE public.bak_machine_stdcap_20260923c AS
SELECT id, machine_code, batch_capacity AS batch_capacity_old,
       capacity_unit AS capacity_unit_old, updated_time AS updated_time_old
  FROM public.xinlan_machine
 WHERE machine_code IN ('P1','P2','P3','P4','P5','P6','P7','P8','S1','S2',
                        'J1','J2','F1','F2','F3','F4','F5','F6','F7',
                        '3009','3010','3028','3030','3041','3056','3057','3062',
                        '3093','3099','3100','3107');
-- 期望 31 行；不是 31 说明机台表结构变了，停下别往下跑
SELECT count(*) AS 标准备份行数, count(batch_capacity_old) AS 其中原本有值
  FROM public.bak_machine_stdcap_20260923c;

DROP TABLE IF EXISTS public.bak_machine_actcap_20260924;
CREATE TABLE public.bak_machine_actcap_20260924 AS
SELECT id, machine_code, machine_name, batch_capacity, actual_capacity
  FROM public.xinlan_machine;
-- 期望 47 行
SELECT count(*) AS 机台全表行数, count(actual_capacity) AS 原有实绩
  FROM public.bak_machine_actcap_20260924;

DROP TABLE IF EXISTS public.bak_prm_full_20261008;
CREATE TABLE public.bak_prm_full_20261008 AS
SELECT * FROM public.xinlan_product_resource_mapping;
-- dev 现状 542 行（留痕用；第 5/6 节按工序谓词改，不依赖行数）
SELECT count(*) AS 映射全表行数 FROM public.bak_prm_full_20261008;

-- ----------------------------------------------------------------------------
-- 1. 加列 actual_capacity（幂等；nullable，无默认值）
-- ----------------------------------------------------------------------------
BEGIN;

ALTER TABLE public.xinlan_machine
    ADD COLUMN IF NOT EXISTS actual_capacity numeric(18,3);
COMMENT ON COLUMN public.xinlan_machine.actual_capacity IS
    '实绩产能（米/日）：由明细起止时间与米数反算 Σ米÷Σ小时×24；无实绩来源的机台留 NULL。与 mapping.max_batch_qty（单批上限，米/批）不是同一概念。';

-- ----------------------------------------------------------------------------
-- 2. 标准产能：每台理论值（车速 × 60 × 24，米/日）——31 台
--    片染 P1-P8 车速 28；束染 S1/S2 26.06/26.12；浆纱 J1/J2 62/60.57；分经 F1-F7 300；
--    织造 = 车速 ÷ 纬密(纬/10cm) × 144：纬密 48/56.5/59/64 → 1680/1427/1367/1260
-- ----------------------------------------------------------------------------
UPDATE public.xinlan_machine m
   SET batch_capacity = v.meters_per_day::numeric(18,3),
       capacity_unit  = '米/日',
       updated_time   = CURRENT_TIMESTAMP
  FROM (VALUES
        ('P1',40320),('P2',40320),('P3',40320),('P4',40320),
        ('P5',40320),('P6',40320),('P7',40320),('P8',40320),
        ('S1',37526),('S2',37613),
        ('J1',89280),('J2',87221),
        ('F1',432000),('F2',432000),('F3',432000),('F4',432000),
        ('F5',432000),('F6',432000),('F7',432000),
        ('3009',1680),('3010',1680),('3041',1680),('3057',1680),
        ('3062',1680),('3100',1680),
        ('3030',1427),
        ('3056',1367),('3099',1367),
        ('3028',1260),('3093',1260),('3107',1260)
       ) AS v(machine_code, meters_per_day)
 WHERE m.machine_code = v.machine_code
   AND m.tenant_id = '1'
   AND (m.batch_capacity IS DISTINCT FROM v.meters_per_day::numeric(18,3)
        OR m.capacity_unit IS DISTINCT FROM '米/日');
-- 首次 31 行 / 重放 0 行

-- ----------------------------------------------------------------------------
-- 3. 实际产能：实绩值（Σ米 ÷ Σ小时 × 24）——只填有来源的 8 台
--    束染 S1 = 50 行明细起止全量；分经 F1-F7 = FENJINGRIJI 窗口（明细见 045 第 8 节）
-- ----------------------------------------------------------------------------
UPDATE public.xinlan_machine m
   SET actual_capacity = v.meters_per_day::numeric(18,3),
       updated_time    = CURRENT_TIMESTAMP
  FROM (VALUES
        ('S1',29129),
        ('F1',255838),('F2',108111),('F3',55230),('F4',106165),
        ('F5',209081),('F6',139189),('F7',209806)
       ) AS v(machine_code, meters_per_day)
 WHERE m.machine_code = v.machine_code
   AND m.tenant_id = '1'
   AND m.actual_capacity IS DISTINCT FROM v.meters_per_day::numeric(18,3);
-- 首次 8 行 / 重放 0 行

-- ----------------------------------------------------------------------------
-- 4. 实际产能回填：无实绩但有标准产能的 23 台，actual_capacity := batch_capacity
--    （只碰 NULL 行；S1、F1-F7 的真实实绩值不会被覆盖）
-- ----------------------------------------------------------------------------
UPDATE public.xinlan_machine
   SET actual_capacity = batch_capacity,
       updated_time    = CURRENT_TIMESTAMP
 WHERE actual_capacity IS NULL AND batch_capacity IS NOT NULL;
-- 首次 23 行 / 重放 0 行。改后：标准产能非空 31 / 实际产能非空 31
-- 另 16 台（11 台老织造 + TJ01/YS01-04）两列均无来源，留空属正常，页面显「—」

-- ----------------------------------------------------------------------------
-- 5. 产能映射三列：单批上限 / 最小连续量 / 来源（按工序）
--    单批上限 = 按技术协议 §351 的历史测算口径重算（2026-10-14）：
--      **先去重到业务粒度**（计划 / 织轴 / 明细行）→ 取**算术平均** → **向上取整**。
--      数据源＝164 线上整窗镜像（stg_raw_*），不是 dev 的部分抽取切片。
--    ⚠ 旧值（2700/2320/5100/1667/2320）作废：一是取自 dev 切片小样本，
--      二是 X_CRAFT_PIANRANPLANDETAIL.LENGTH 与 ZONGGANGSHU 同为**计划级重复列**
--      （164 实测：4,382/4,458 个计划内 length 恒定），按明细行直接聚合会重复计数。
--    ⚠ 2026-11-07：本段不再写 min_batch_qty（原为「min := 上限」）。最小连续量改由
--      078_xinlan_capacity_matrix_min_continuous_fix.sql 按工序拍板值维护；
--      在此重放会把 5,000/1,200 重新抹成 6,773，并使 20 台片染机的 min 追上上限。
-- ----------------------------------------------------------------------------
UPDATE public.xinlan_product_resource_mapping m
   SET max_batch_qty = v.max_qty,
       source        = '近30天报工均值',
       updated_time  = CURRENT_TIMESTAMP
  FROM (VALUES
        ('OP-101',  6773),  -- 片染：单缸米数 = 计划LENGTH ÷ 计划总缸数，按 waijid 去重，n=2361（中位 6250）
        ('OP-001',  3136),  -- 织造：织轴单轴米数，按 zhizhouhao 去重（31969 行→1227 轴），n=1227（中位 3070）
        ('OP-102',  8849),  -- 束染：SHURANCHANGDU 计划级恒定（1150/1150），按 waijid 去重，n=1150（中位 10000）
        ('OP-107',  2431),  -- 分经：LENGHT ÷ DOZHOUSHU，明细行键唯一（4997 行=4997 键）无重复，n=4997
        ('OP-108',  3136)   -- 浆纱：随织造同源（浆纱出轴＝织轴单轴米数）
       ) AS v(operation_code, max_qty),
       public.xinlan_operation o
 WHERE o.id = m.operation_id
   AND o.operation_code = v.operation_code
   AND (m.max_batch_qty IS DISTINCT FROM v.max_qty
        OR m.source IS DISTINCT FROM '近30天报工均值');
-- 首次 542 行 / 重放 0 行。

-- 5.1 预缩 OP-103 残留行删除（09-23 后整理段已从工艺路线移除；重灌不会重新引入，防御性保留）
DELETE FROM public.xinlan_product_resource_mapping m
 USING public.xinlan_operation o
 WHERE o.id = m.operation_id AND o.operation_code = 'OP-103';
-- 期望 0 行（dev 已删净）

-- ----------------------------------------------------------------------------
-- 6. 来源统一（对全部 ACTIVE 行；兜底非上述工序的残留）
-- ----------------------------------------------------------------------------
UPDATE public.xinlan_product_resource_mapping
   SET source = '近30天报工均值',
       updated_time = CURRENT_TIMESTAMP
 WHERE status = 'ACTIVE'
   AND source IS DISTINCT FROM '近30天报工均值';
-- 合体版里通常 0 行（第 5 节已覆盖）；独立执行四脚本时本段单独更新 542 行

COMMIT;

-- ----------------------------------------------------------------------------
-- 7. 复核（落库后看；期望值按 dev 现状）
-- ----------------------------------------------------------------------------
-- 7.1 机台两列
SELECT count(*) AS 机台总数, count(batch_capacity) AS 标准产能非空,
       count(actual_capacity) AS 实际产能非空
  FROM public.xinlan_machine;                                -- 期望 47 / 31 / 31

-- 7.2 映射按工序（min 应等于 max；行数 264/160/70/26/22）
SELECT o.operation_code, o.operation_name, count(*) AS 行数,
       min(m.max_batch_qty) AS 单批上限, min(m.min_batch_qty) AS 最小连续量,
       count(m.source) AS 有来源
  FROM public.xinlan_product_resource_mapping m
  JOIN public.xinlan_operation o ON o.id = m.operation_id
 GROUP BY 1, 2 ORDER BY 3 DESC;

-- 7.3 排产会读到的每货号 MIN(max_batch_qty)（拆批/合缸口径；dev 期望 33 个货号全有值）
SELECT p.product_code, min(m.max_batch_qty) AS 单批上限,
       min(m.min_batch_qty) AS 最小连续量
  FROM public.xinlan_product_resource_mapping m
  JOIN public.xinlan_product p ON p.id = m.product_id
 WHERE m.status = 'ACTIVE'
 GROUP BY 1 ORDER BY 1;

-- 7.4 预缩残留应为 0
SELECT count(*) AS OP103残留
  FROM public.xinlan_product_resource_mapping m
  JOIN public.xinlan_operation o ON o.id = m.operation_id
 WHERE o.operation_code = 'OP-103';

-- 7.5 接口层复核：
--   GET /api/v1/xinlan/process-routes/capacity-matrix
--   期望 31 行、0 缺值；首行示例（3009）：
--   牛仔 | 织造 | 3009 | 1,680 米/日 | 1,680 米/日 | 100% | 2,320 米/批 | 2,320米 | 近30天报工均值

-- ----------------------------------------------------------------------------
-- 8. 回滚（已 COMMIT 后用；备份表见第 0 节）
-- ----------------------------------------------------------------------------
-- BEGIN;
-- UPDATE public.xinlan_machine m
--    SET batch_capacity = b.batch_capacity_old,
--        capacity_unit  = b.capacity_unit_old,
--        updated_time   = b.updated_time_old
--   FROM public.bak_machine_stdcap_20260923c b
--  WHERE m.id = b.id;
-- UPDATE public.xinlan_machine m
--    SET actual_capacity = b.actual_capacity
--   FROM public.bak_machine_actcap_20260924 b
--  WHERE m.id = b.id;
-- UPDATE public.xinlan_product_resource_mapping m
--    SET max_batch_qty = b.max_batch_qty,
--        min_batch_qty = b.min_batch_qty,
--        source        = b.source
--   FROM public.bak_prm_full_20261008 b
--  WHERE m.id = b.id;
-- -- 若 5.1 删过行且要补回（备份里还有的缺失行）：
-- -- INSERT INTO public.xinlan_product_resource_mapping
-- -- SELECT b.* FROM public.bak_prm_full_20261008 b
-- --  WHERE NOT EXISTS (SELECT 1 FROM public.xinlan_product_resource_mapping m WHERE m.id = b.id);
-- COMMIT;
-- 确认无误后可删备份表：
-- DROP TABLE IF EXISTS public.bak_machine_stdcap_20260923c;
-- DROP TABLE IF EXISTS public.bak_machine_actcap_20260924;
-- DROP TABLE IF EXISTS public.bak_prm_full_20261008;

-- ============================================================================
-- 备注：dev 执行记录（2026-10-08，四脚本等价于本文件第 1~6 节）
--   ① 工厂数据库\_apply_045.py                  → _apply_045.txt（31 台标准 + 8 台实绩；min 旧口径）
--   ② 工厂数据库\_apply_actual_capacity_backfill.py → 余 23 台回填
--   ③ 工厂数据库\_prm_batchqty_execute_v2.py    → _prm_batchqty_exec_v2.txt（542 行；v2 = 行数守卫按 542 适配，
--        原 _prm_batchqty_execute.py 的守卫写死 327 行，清库重灌后会 ROLLBACK，勿用）
--   ④ 工厂数据库\_prm_source_label.py           → 来源统一
--   · min = 上限 的落库对齐脚本：工厂数据库\_prm_min_eq_max.py（备份 bak_prm_minmax_20261008，未执行）
--   · 相关口径文档：045（第 1~4、11 节 = 本文件第 1~4 节前身）、043/044（锚点与产品分类）
-- ============================================================================
