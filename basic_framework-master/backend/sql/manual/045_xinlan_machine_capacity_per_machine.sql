-- ============================================================================
-- 045_xinlan_machine_capacity_per_machine.sql
-- 日期：2026-09-23   环境：192.168.16.188 / xinlan_auxiliary_schedule / public
-- 状态：**第 1~4 节已于 2026-09-23 执行到 public**（执行器 工厂数据库\_apply_045.py）
-- 背景：043 把 22 台机的 batch_capacity 一律写成「用户锚点」（织造 12 台全是 1,400），
--       用户 2026-09-23 反馈「标准产能、实际产能算的不对，不能是固定值，每个机台应该不同」，
--       并拍板：
--         ① 标准产能 = 每台理论值（车速 × 60 × 24），不再用同一个锚点；
--         ② 实际产能 = 每台实绩值（Σ米 ÷ Σ小时 × 24），无实绩的留空；
--         ③ 实绩值单独存 xinlan_machine.actual_capacity（米/日），
--            不复用 mapping.max_batch_qty（那是单批上限，量纲是米/批，供拆批判定用）。
-- ----------------------------------------------------------------------------
-- 取数口（实测）
--   页面列        字段                                          出处
--   标准产能      xinlan_machine.batch_capacity                  service.py → p0-foundation.js
--   实际产能      xinlan_machine.actual_capacity（本次新增）      同上
--   效率          mapping.efficiency_factor（全 =1 → 前端显示 100%）p0-foundation.js
--   有效产能      前端算 实际产能 × 效率                            p0-foundation.js
--   最小连续量    mapping.min_batch_qty                            p0-foundation.js
--   单位后缀      machine.capacity_unit（本次 31 台统一 '米/日'）
-- 标准产能口径：ERP 车速 × 60 × 24（24h = 日有效小时）
--   片染     X_CRAFT_PIANRANPLAN.CHESU        28       → 40,320
--   束染     X_CRAFT_SHURANPLAN.SRCHESU       S1 26.06 / S2 26.12 → 37,526 / 37,613
--   浆纱     X_CRAFT_SHURANPLAN.JRCHESU       J1 62 / J2 60.57   → 89,280 / 87,221
--   分经     X_CRAFT_SHURANPLAN.FJCHESU       300          → 432,000（7 台同值）
--   织造     X_ZHIZAOZHIZHOUGONGYIKA.CHESU 560 ÷ WEIMI(纬/10cm) × 144 → 米/日
--            纬密 48 → 1,680；56.5 → 1,427；59 → 1,367；64 → 1,260
-- 实际产能口径：明细起止时间 + 米数（实测，见 _machine_level_capacity_probe3.txt）
--   束染 S1  50 行全有起止，444,245 米 ÷ 366.02 h × 24 = 29,129
--   分经 F1  187,955 米 ÷ 17.63 h × 24 = 255,838     F2 66,646 / 14.80 = 108,111
--        F3  22,372 / 9.72 = 55,230                  F4 28,463 / 6.43  = 106,165
--        F5  55,225 / 6.34 = 209,081                 F6 22,760 / 3.92  = 139,189
--        F7  17,547 / 2.01 = 209,806
--   无实绩（留空）：片染 P1-P8（头表 SHURANSHIJIAN 0/90）、束染 S2（明细无 S2 行）、
--       浆纱 J1/J2（明细上机 0/50、米数 0/42）、织造 12 台（上轴→了机全为负/0）
-- 影响面
--   · machine.batch_capacity / actual_capacity **只被产能矩阵接口读**（显示用），
--     排产、拆批、合缸都不读 machine，而读 mapping.max_batch_qty → 本节是纯显示改动。
--   · 不会被 ETL 洗掉：xinlan_machine 由 20_seed_machine.sql 直接写 public，其
--     INSERT 列清单与 ON CONFLICT DO UPDATE 都不含这两列（已核对 20_seed_machine.sql:55/119）。
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 0. 备份（先落盘再改；回滚只依赖这两张表）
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
-- 期望 31 行；不是 31 就停下别往下跑
SELECT count(*) AS 备份行数, count(batch_capacity_old) AS 其中原本有值
  FROM public.bak_machine_stdcap_20260923c;

-- ----------------------------------------------------------------------------
-- 1. 加列 actual_capacity（幂等；nullable，无默认值）
-- ----------------------------------------------------------------------------
ALTER TABLE public.xinlan_machine
    ADD COLUMN IF NOT EXISTS actual_capacity numeric(18,3);
COMMENT ON COLUMN public.xinlan_machine.actual_capacity IS
    '实绩产能（米/日）：由明细起止时间与米数反算 Σ米÷Σ小时×24；无实绩来源的机台留 NULL。与 mapping.max_batch_qty（单批上限，米/批）不是同一概念。';

-- ----------------------------------------------------------------------------
-- 2. 标准产能：每台理论值（车速 × 60 × 24）
-- ----------------------------------------------------------------------------
UPDATE public.xinlan_machine m
   SET batch_capacity = f.meters_per_day::numeric(18,3),
       capacity_unit  = '米/日',
       updated_time   = CURRENT_TIMESTAMP
  FROM (SELECT unnest(%s::text[]) AS code,
               unnest(%s::int[])  AS meters_per_day) f
 WHERE m.machine_code = f.code AND m.tenant_id = '1';

-- 展开后的 VALUES（脚本内以数组参数传入，此处留档）
--   P1..P8       40320  片染 车速 28 米/分
--   S1 37526 / S2 37613 束染 车速 26.06 / 26.12 米/分
--   J1 89280 / J2 87221 浆纱 车速 62 / 60.57 米/分
--   F1..F7      432000  分经 车速 300 米/分
--   3009 3010 3041 3057 3062 3100   1680  织造 纬密 48
--   3030                            1427  织造 纬密 56.5
--   3056 3099                       1367  织造 纬密 59
--   3028 3093 3107                  1260  织造 纬密 64

-- ----------------------------------------------------------------------------
-- 3. 实际产能：只填有实绩的 8 台（束染 S1 + 分经 F1-F7），其余留 NULL
-- ----------------------------------------------------------------------------
UPDATE public.xinlan_machine m
   SET actual_capacity = f.meters_per_day::numeric(18,3),
       updated_time    = CURRENT_TIMESTAMP
  FROM (SELECT unnest(%s::text[]) AS code,
               unnest(%s::int[])  AS meters_per_day) f
 WHERE m.machine_code = f.code AND m.tenant_id = '1';
--   S1 29129
--   F1 255838 / F2 108111 / F3 55230 / F4 106165 / F5 209081 / F6 139189 / F7 209806

-- ----------------------------------------------------------------------------
-- 4. 校验（落库后看）
-- ----------------------------------------------------------------------------
SELECT machine_code, machine_type, batch_capacity AS 标准产能,
       actual_capacity AS 实际产能, capacity_unit AS 单位,
       CASE WHEN actual_capacity IS NOT NULL AND batch_capacity > 0
            THEN round(actual_capacity / batch_capacity * 100, 1) END AS 实绩率
  FROM public.xinlan_machine
 WHERE batch_capacity IS NOT NULL OR actual_capacity IS NOT NULL
 ORDER BY machine_type, machine_code;
-- 期望：标准产能 31 台；实际产能 8 台（S1 + F1-F7）；织造 4 个档位、分经 7 台同 432000

-- ----------------------------------------------------------------------------
-- 5. 回滚（已 COMMIT 后用）
-- ----------------------------------------------------------------------------
-- BEGIN;
-- UPDATE public.xinlan_machine m
--    SET batch_capacity = b.batch_capacity_old,
--        capacity_unit  = b.capacity_unit_old,
--        updated_time   = b.updated_time_old
--   FROM public.bak_machine_stdcap_20260923c b
--  WHERE m.id = b.id;
-- ALTER TABLE public.xinlan_machine DROP COLUMN IF EXISTS actual_capacity;
-- COMMIT;
-- 自检：SELECT count(*) FROM public.xinlan_machine WHERE actual_capacity IS NOT NULL;  -- 期望 0

-- ----------------------------------------------------------------------------
-- 6. 收尾（确认页面与排产都无误后再删）
-- ----------------------------------------------------------------------------
-- DROP TABLE IF EXISTS public.bak_machine_stdcap_20260923c;

-- ----------------------------------------------------------------------------
-- 7. 配套改动（本次一并提交）
--   · backend/app/plugin/module_xinlan/equipment/model.py  MachineModel 加 actual_capacity
--   · backend/.../process_route/service.py  capacity_matrix_service 返回 machine.actual_capacity
--   · frontend/public/xinlan-v3.3.21/assets/js/p0-foundation.js
--       实际产能/有效产能两列改读 actual_capacity（单位随 capacity_unit，'米/日'）；
--       编辑弹窗「实际产能」改名「单批上限」，仍写 mapping.max_batch_qty（米/批）。
--   · 后端改的是 Python 代码 → 必须重启后端（dev 热重载不可信）再验证。
--   · 不需要同步 test 镜像 / stg_clean DDL：本库无 test schema，stg 下也无 machine 表
--     （机台由 20_seed_machine.sql 直接写 public）。
-- ============================================================================
