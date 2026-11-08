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
--   · frontend/public/xinlan-v3.3.21/assets/js/master-data.js  registerCapacityMatrix
--       原来写 actualCapacity: Number(row.actualCapacity || row.standardCapacity || row.capacity || 0)
--       —— 实绩缺值时回落成标准产能，页面「实际产能」于是恒等于「标准产能」（就是用户问的
--       「为什么标准产能还小于实际产能」的观感来源）。已改为：缺值保持 null，
--       渲染成「—」；productCapacity / getCapacityForPlan / validate 三处同步只认 >0 的实绩。
--   · backend/.../schedule/service.py  ScheduleService._effective_capacity（2026-09-24 统一口径）
--       CP-SAT「候选设备产能高低」罚分的基准原本恒取 machine.batch_capacity（标准产能），
--       与策略口径名「产品 × 设备实际产能」不符。已改为：非「设备额定产能」口径优先取
--       machine.actual_capacity，无实绩（NULL 或 ≤0）回落 batch_capacity；「设备额定产能」
--       口径仍只用 batch_capacity 且不乘效率系数。用户拍板「回落标准产能」——行为变化
--       只落在有实绩的 8 台（S1、F1–F7），其余 23 台与改前完全一致。
--       单测 8/8：`工厂数据库\_check_effective_capacity.py` → `_check_effective_capacity.txt`。
--   · 后端改的是 Python 代码 → 必须重启后端（dev 热重载不可信）再验证。
--   · 不需要同步 test 镜像 / stg_clean DDL：本库无 test schema，stg 下也无 machine 表
--     （机台由 20_seed_machine.sql 直接写 public）。
-- ============================================================================

-- ============================================================================
-- 8. 【产能口径】2026-09-24 定 —— 有最新数据时按此重算
--    用户批复：「先有口径，有最新数据时，按最新数据来算」。本节是这两列的维护契约，
--    数据到位后跑 `工厂数据库\_actual_capacity_recompute.py`（默认只读，加 --apply 落库）。
-- ----------------------------------------------------------------------------
-- 列          公式                                        当前状态（2026-09-24）
-- 标准产能    车速 × 60 × 24（米/日）                      31 台已落库（第 2 节）
-- 实际产能    Σ米 ÷ Σ实绩小时 × 24（米/日）                8 台已落库（第 3 节）；窗口=最新数据
-- 效率        实际产能 ÷ 标准产能                          mapping.efficiency_factor 现全 =1 → 100%
-- 有效产能    实际产能 × 效率（前端算）                     —
-- 最小连续量  工艺主表 MIN_CONT_METER                      落到 mapping.min_batch_qty
--
-- 标准产能的来源优先级（ERP 没有「工艺主表」时逐级回落）
--   ① 工艺主表 STANDARD_SPEED（米/时）—— **ERP 全库无此列**，仅有占位
--   ② 计划头车速（米/分）：片染 PLAN.CHESU / 束染 PLAN.SRCHESU / 浆纱 PLAN.JRCHESU /
--      分经 PLAN.FJCHESU —— 现用这一档
--   ③ 织造：工艺卡 CHESU（纬/分）÷ WEIMI（纬/10cm）× 144
-- 实际产能的取数口与窗口
--   束染  X_CRAFT_SHURANPLANDETAIL，jitai 分组，`fenjingjitai is null` 的束染行，
--         窗口列 SHURANSHIJIAN，按 (起止+米数) 去重（同一缸会被多行重复写入）
--   分经  同表，fenjingjitai 分组，窗口列 FENJINGRIJI，米数 FENJINGCHANGDU
--   片染  PLAN ⨝ DETAIL(ON WAIJID = PLAN.PLANID)，缸米数 = LENGTH ÷ ZONGGANGSHU，
--         实绩工时 = FINISHTIME − SHURANSHIJIAN（两者必须非空）
--   浆纱/织造：无来源 → 留空（明细上机 0/50、米数 0/42；上轴→了机全为负或 0）
-- 数据缺口（要工厂补，补完本节口径即可直接出数）
--   ① 工艺主表：PRGONGYIDAN → 标准车速 + 最小连续量（现 PRGONGYIDAN 头表 0/90 有值）
--   ② SHURANSHIJIAN / 明细 ARMSHAFTTIME 上机时间回填（现 0/90、0/50）
--   ③ 停机台账：有效开机工时（EffectiveHours）（ERP 25 表全列注释扫「停机/工时/效率」0 命中）
-- ⚠ 两个必踩的坑
--   · DETAIL **没有 PLANID 列**，写 `ON d.PLANID = h.PLANID` 会 ORA-00904；真外键是 WAIJID。
--   · `SUM(LENGTH)` 是按轴数翻倍（缸 181105：13 行 × 32,300 = 419,900，真值 32,300）
--     → 必须 `LENGTH ÷ ZONGGANGSHU`，或先按缸去重。
-- ============================================================================
-- 9. 【排产时长口径】2026-09-24 定 —— 排产工期改为按本矩阵折算（用户拍板）
--    用户原话：「我需要的是按照产能矩阵的数据来进行。先预留口径，先按实际产能=标准产能
--    来算，有数据后再根据真实算法来算」；多设备口径问的答复是「按实际分配到的设备」。
-- ----------------------------------------------------------------------------
--    · 新 helper `schedule/service.py::ScheduleService._machine_minutes`
--      = 按米计量的工序用 `加工量 ÷ 有效产能(米/日) × 1440 分钟`；
--        有效产能 = _effective_capacity（实际产能优先，缺失回落标准产能 × 效率）；
--        按批计量的固定工时工序（上机/穿综/束染序1/片染序1/织造序1-2，quantity_unit 非 M）
--        与设备没有产能数据时，回落 `_operation_minutes`（工艺卡节拍/FIXED），不臆造时长。
--    · 每台候选设备各算一份时长（同一工序落不同设备 → 工期不同），四处全部接通：
--      ① `_solve_cp_sat`：durations 按设备建，interval/chunk 总量/负荷均衡/产能罚分都用各自值
--      ② 顺序回退 `_assign_window`：按 durations[machine] 找窗口
--      ③ 合缸共享染色任务：按 total_qty 与候选染缸各算一份
--      ④ `analyze_insert` 插单试算：同口径
--      依赖关系（FF/SF）用候选里**最快**的时长反推最早开工——那是「任何候选设备都满足
--      先后关系」的保守下界；FS 关系不使用该值。
--    · 实测影响（20000 米，`工厂数据库\_check_machine_minutes.txt`）：
--        片染 P1-P8 715 分钟（与改造前一致，40320÷1440=28 米/分 = 原节拍）
--        织造 3009/3028 = 17143 / 22858 分钟（改造前 56431 分钟，因矩阵口径 1260~1680 米/日
--        ≫ 原 rate_source 的 0.29~0.354 米/分，差 3.9 倍）；分经按实绩产能分化
--        113~522 分钟（改造前一律 67 分钟）；束染 S1 989 / S2 766。
--    · ⚠ 本机两个 Python 解释器（系统 3.11 与 backend/.venv）**都没装 ortools**，
--      requirements.txt 也没有 → `cp_model is None`，`_solve_cp_sat` 直接 return None，
--      排产实际恒走顺序启发式（plan.solver_status=SEQUENTIAL_HEURISTIC）。CP-SAT 那处
--      改动已同步改好，装回 ortools 后即按新口径生效。
--    · 回归脚本（都只读，不落库）：
--        `工厂数据库\_check_machine_minutes.py`     单测 10 例 + 全机台时长表
--        `工厂数据库\_check_insert_analysis_durations.py`  插单试算接口核对
--        `工厂数据库\_check_generate_plan_dryrun.py`  真跑 generate_plan 后 rollback（0 落库）
-- ============================================================================
-- 10.【CP-SAT 解锁】2026-09-24 —— 装 ortools + 修「过去任务窗被截到 0」缺陷
--    用户原话：「装 ortools 并重新排产验证」。
-- ----------------------------------------------------------------------------
--    · ortools 已装（系统 Python 3.11，`python -m pip install ortools` → 9.15.6755）。
--      requirements.txt 仍**未**加入，换环境要重装，否则 CP-SAT 会静默退回顺序启发式。
--    · 缺陷根因：`_solve_cp_sat` 里 `minute(v) = max(0, (v-epoch)//60)`，epoch 取的是
--      「现在」。凡是 start_at 已经在 now 之前的锁定任务都会被截成从 0 起；同一台设备
--      上有两条这样的任务（例：S2/3597 的 task 1112 00:00~02:34 + task 1118 02:34~05:08，
--      epoch=03:15 时被截成 [0,1] 与 [0,112]）→ 固定区间人为重叠 → `AddNoOverlap`
--      立刻判 INFEASIBLE（0.0s 返回）。库里其实 0 对真实重叠，重叠完全由截断造出来。
--    · 修复：注入前先判 `minute(end_at) <= 0`（该锁定任务在 now 之前就结束了，设备已空）
--      → 跳过，不注入占用、也不计负荷。仍在进行的任务保留 `[0, end]` 占用。
--      位置：`schedule/service.py` CP-SAT 段两处（固定区间注入 + machine_free/locked 统计）。
--    · 实测：修复前 `_check_cp_sat_durations.py` → INFEASIBLE（18 条窗全注入时）；
--      修后 → OPTIMAL，15.3s，objective=868809；`_check_generate_plan_dryrun.py` 走真入口
--      `generate_plan` 返回 `solver_status=CP_SAT, algorithm_fallback=None`（3 条任务时长
--      全部与矩阵期望一致，7 张表行数不变、0 落库）。
--    · ⚠ 行为变化：修好之后 CP-SAT 才真正启用 —— 排产引擎由顺序启发式切到 CP-SAT，
--      输出方案可能与之前不同。若需退回启发式，卸载 ortools（或把 requirements 里那行拿掉）
--      即可复现旧行为。
--    · 分段核对口径：可中断工序跨班次窗口时 `end-start` 是首末片段跨度，不等于加工分钟；
--      两个回归脚本已改为比对「片段 processing_minutes 之和」。
-- ============================================================================
-- 11.【实际产能回填至 31/31】2026-09-24 晚（用户选「回填 23 台 = 标准产能」）
-- ----------------------------------------------------------------------------
--    起因：用户复问「实际产能还是没有显示」。实查 xinlan_machine 47 台里 actual_capacity
--    只有 8 台（S1 + F1–F7），其余有标准产能的 23 台为 NULL → 矩阵接口原样返回 NULL，
--    页面渲染成「—」，不是接口/前端 bug。
--    · UPDATE public.xinlan_machine
--         SET actual_capacity = batch_capacity, updated_time = CURRENT_TIMESTAMP
--       WHERE actual_capacity IS NULL AND batch_capacity IS NOT NULL;   -- 影响 23 行
--      回填对象 = 织造 12 台（3009…3107）+ J1/J2 + P1–P8 + S2。
--    · 备份 public.bak_machine_actcap_20260924（整表 47 行，含原 8 台实绩值）；
--      回滚 = UPDATE xinlan_machine m SET actual_capacity = b.actual_capacity,
--             updated_time = CURRENT_TIMESTAMP FROM public.bak_machine_actcap_20260924 b
--             WHERE m.id = b.id;
--      执行器 `工厂数据库\_apply_actual_capacity_backfill.py` → `_apply_actual_capacity_backfill.txt`。
--    · 校验：标准产能非空 31 / 实际产能非空 31；分经 F1–F7 与束染 S1 的真实实绩值**未动**
--      （只回填 NULL 行）。接口 `GET /process-routes/capacity-matrix` 实测 31 行、
--      12 台织造 + J1/J2 + P1–P8 + S2 都有 actual 值。
--    · 仍有 16 台两列都空（11 台老织造 018/151/169/195/211/5027/5106/5128/5183/5194/5213
--      + TJ01 + YS01–04）→ 页面仍显「—」。这些没有标准产能来源，不臆造。
-- ============================================================================
-- 12.【CP-SAT 首次真实排产】2026-09-24 晚（用户批「跑 MW261993-01」）
-- ----------------------------------------------------------------------------
--    · 快照：generate 会写的 11 张表整表备份为 `bak_<表名>_20260924b`
--      （plan/task/task_batch/task_segment/snapshot/plan_metric/change_audit/
--       lock_event/beam/beam_usage_history/resource_reservation），执行器
--       `工厂数据库\_snapshot_before_generate.py` → `_snapshot_before_generate.txt`。
--    · 调用 `POST /schedules/generate` body `{"plan_name":"CP-SAT 首次生效 MW261993-01",
--      "production_order_no":"MW261993-01"}` → 新方案 **plan 255 `TRIAL-20260924032813-5052f0`**，
--      status=TRIAL、solver_status=**CP_SAT**、algorithm_fallback=None、3 条任务。
--    · 实测任务（批次 165，6000 米）：片染 P8 加工 215（期望 215）/ 浆纱 J1 片段 2 条共 97（期望 97）/
--      织造 3030 片段 13 条共 6055（期望 6055）—— 与产能矩阵折算完全一致。
--    · 副作用：旧 TRIAL 方案 251 及其 3 条任务转 CANCELLED（generate 自身的作废逻辑）；
--      xinlan_beam 82 行、xinlan_resource_reservation 105 行**未变**（本单未锁新轴）。
--      CONFIRMED 的 plan 240（MW261991 组）未受影响。
--      执行器 `工厂数据库\_run_generate_mw261993.py` → `_run_generate_mw261993.txt`。
-- ============================================================================
