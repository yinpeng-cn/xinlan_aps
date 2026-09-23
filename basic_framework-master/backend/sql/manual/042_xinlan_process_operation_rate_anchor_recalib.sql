-- ============================================================================
-- 042_xinlan_process_operation_rate_anchor_recalib.sql
-- 日期：2026-09-23   环境：192.168.16.188 / xinlan_auxiliary_schedule / public
-- 状态：**已于 2026-09-23 19:19 执行到 public**（UPDATE 23，复核后 COMMIT；幂等复跑 UPDATE 0）。
--       备份表 public.bak_xpop_rate_20260923（23 行）已留，回滚见第 4 节。
--       执行记录：工厂数据库\_042_exec.txt。
-- ----------------------------------------------------------------------------
-- 背景
--   14_clean_process.sql 的 stage_rate_raw 本轮改了两件事，public 里已存在的
--   23 行节拍（xinlan_process_operation.rate_m_per_min）要同步跟上：
--     ① 织造纬密单位修正：原式把 WEIMI 当成「纬/英寸」除以 39.3701，得出
--        12~36 纬/英寸（牛仔实际 3.8~7.8 纬/厘米），节拍被压低 3.937 倍。
--        改为「纬/10cm ÷ 10」；锚点 1,400 米/日反证该口径。
--     ② 三条日产量锚点折算（用户口径 2026-09-23：排产按 24 小时连续占用算，
--        节拍要取「实际米/日 ÷ 1440」而非 ERP 名义车速）：
--          片染 21,168 米/日 ÷ (28×1440=40,320) = 0.525
--          束染 27,522 米/日 ÷ (26.08×1440=37,556) = 0.7328
--          织造 1,400 米/日 ÷ (实库 82 行理论均值 1,549) = 0.9036
--        于是 public 侧的乘数：
--          片染 ×0.525 / 束染 ×0.7328 /
--          织造 ×(39.3701/10×0.9036) = ×3.5574822
--   清洗式与 99 已同步改完，但 21_load_public 本轮把 rate_m_per_min /
--   rate_source 加进了 xcmp（保护人工标定不被整批回写抹掉），xcmp 只作用于
--   UPDATE 分支，**所以已存在的 23 行不会由回写刷新，必须靠本脚本落库**。
--   新路线（以后每次 ETL 新插入的行）会直接带上正确节拍，无需本脚本。
-- 影响面（实测 public 现状：87 行，其中 rate_m_per_min 非空 46 行 = BY_QUANTITY 全部、
--   NULL 41 行 = FIXED 全部；非空里本脚本只动 23 行，见 _rate_public_totals.txt）
--   片染 OP-101：5 行 28.000000 → 14.700000 米/分（= 21,168 米/日）
--   束染 OP-102：6 行 26.000000 → 19.052800 米/分（= 27,436 米/日）
--   织造 OP-001：12 行 0.290286/0.330791/0.354418（折算仅 418~510 米/日）
--                → 1.032687/1.176783/1.260836 米/分（= 1,487/1,695/1,816 米/日）
--   另 23 行有节拍但无锚点，本脚本一律不动：整经 600、球经 300、分经 300（后三条转速
--     被当成米/分用，折算 43~86 万米/日，明显偏快）、浆纱 60；要收口需另给锚点。
--   其余 41 行 rate_m_per_min 为 NULL（上机/穿综等 FIXED 工序），不动。
--   duration_mode / standard_qty / quantity_unit / description 都不改；
--   BY_QUANTITY 行的 standard_minutes 按新节拍重算（与 14 的 ceil(量÷节拍) 同式）。
-- 幂等：rate_source 已含「锚点」标记的行不再重复乘，可安全重跑。
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 0. 备份（先落盘再改；回滚只依赖这张表）
-- ----------------------------------------------------------------------------
DROP TABLE IF EXISTS public.bak_xpop_rate_20260923;
CREATE TABLE public.bak_xpop_rate_20260923 AS
SELECT t.id,
       t.tenant_id,
       t.route_id,
       t.seq_no,
       o.operation_code,
       o.operation_name,
       t.duration_mode,
       t.standard_qty,
       t.quantity_unit,
       t.rate_m_per_min AS rate_old,
       t.rate_source    AS rate_src_old,
       t.standard_minutes AS minutes_old,
       t.updated_time
  FROM public.xinlan_process_operation t
  JOIN public.xinlan_operation o ON o.id = t.operation_id
 WHERE t.rate_m_per_min IS NOT NULL
   AND o.operation_code IN ('OP-101', 'OP-102', 'OP-001');

-- 期望 23 行（片染 5 / 束染 6 / 织造 12）；不是 23 就先停下别往下跑
SELECT operation_code, operation_name, count(*) AS n,
       min(rate_old) AS mn, max(rate_old) AS mx
  FROM public.bak_xpop_rate_20260923
 GROUP BY 1, 2 ORDER BY 1;

-- ----------------------------------------------------------------------------
-- 1. 改节拍（一个事务；第 2 节校验通过再 COMMIT）
-- ----------------------------------------------------------------------------
BEGIN;

UPDATE public.xinlan_process_operation t
   SET rate_m_per_min   = round(b.rate_old * f.factor, 6),
       rate_source      = COALESCE(b.rate_src_old, '（改前无来源留痕）')
                          || ' ×' || trim(to_char(f.factor, 'FM999999990.9999999'))
                          || '（锚点标定 2026-09-23'
                          || CASE WHEN f.note IS NOT NULL
                                 THEN '：' || f.note ELSE '' END || '）',
       standard_minutes = CASE
                            WHEN b.duration_mode = 'BY_QUANTITY'
                                 AND b.standard_qty > 0
                                 AND round(b.rate_old * f.factor, 6) > 0
                              THEN greatest(1,
                                   ceil(b.standard_qty / round(b.rate_old * f.factor, 6))::int)
                            ELSE b.minutes_old
                          END,
       updated_time     = CURRENT_TIMESTAMP
  FROM (
        SELECT 'OP-101' AS operation_code, 0.525::numeric AS factor,
               '片染 21168 米/日' AS note
        UNION ALL SELECT 'OP-102', 0.7328, '束染 27522 米/日'
        -- 织造 3.5574822 = 39.3701/10（纬密单位修正）× 0.9036（1400 米/日 锚点）
        UNION ALL SELECT 'OP-001', 3.5574822,
               '织造纬密改按 纬/10cm，并折算到 1400 米/日'
       ) f
  JOIN public.bak_xpop_rate_20260923 b ON b.operation_code = f.operation_code
 WHERE t.id = b.id                                   -- UPDATE 目标表只能在 WHERE 里关联
   AND COALESCE(t.rate_source, '') NOT LIKE '%锚点标定%';   -- 幂等：改过的不再乘

-- ----------------------------------------------------------------------------
-- 2. 校验（COMMIT 前肉眼看这三段）
-- ----------------------------------------------------------------------------
SELECT o.operation_code, o.operation_name, count(*) AS n,
       min(t.rate_m_per_min) AS mn, max(t.rate_m_per_min) AS mx,
       round(max(t.rate_m_per_min) * 1440, 0) AS 折算米每日_上限,
       min(t.standard_minutes) AS min_min, max(t.standard_minutes) AS max_min
  FROM public.xinlan_process_operation t
  JOIN public.xinlan_operation o ON o.id = t.operation_id
 WHERE t.rate_m_per_min IS NOT NULL
 GROUP BY 1, 2 ORDER BY 1;

-- 期望：片染 14.700000（=21168 米/日）、束染 19.052800（≈27436）、
--       织造 1.032687~1.260836；standard_minutes 相应变化：片染 ×1.905（÷0.525，
--       如 179→341 分）、束染 ×1.365（÷0.7328，如 462→630 分）、
--       织造 ÷3.557（如 12,093→3,400 分）。临时表 dry-run 实测值即此。

-- 抽查 6 行逐值对照
SELECT b.operation_name, b.id, b.route_id, b.standard_qty,
       b.rate_old, t.rate_m_per_min AS rate_new,
       round(t.rate_m_per_min * 1440, 0) AS 米每日,
       b.minutes_old, t.standard_minutes AS minutes_new, t.rate_source
  FROM public.bak_xpop_rate_20260923 b
  JOIN public.xinlan_process_operation t ON t.id = b.id
 WHERE t.rate_source LIKE '%锚点标定%'
 ORDER BY b.operation_name, b.id
 LIMIT 30;

-- 还有没有漏网的旧织造公式行（期望 0）
SELECT count(*) AS 仍带_39_3701_的行数
  FROM public.xinlan_process_operation
 WHERE rate_source LIKE '%39.3701%' AND rate_source NOT LIKE '%锚点标定%';

-- ----------------------------------------------------------------------------
-- 3. 落库（第 2 节符合预期才执行；否则 ROLLBACK;）
-- ----------------------------------------------------------------------------
COMMIT;
-- ROLLBACK;

-- ----------------------------------------------------------------------------
-- 4. 回滚（第 3 节已 COMMIT 后用这段，逐列还原）
-- ----------------------------------------------------------------------------
-- BEGIN;
-- UPDATE public.xinlan_process_operation t
--    SET rate_m_per_min   = b.rate_old,
--        rate_source      = b.rate_src_old,
--        standard_minutes = b.minutes_old,
--        updated_time     = b.updated_time
--   FROM public.bak_xpop_rate_20260923 b
--  WHERE t.id = b.id;                    -- 备份表 23 行，全部还原
-- COMMIT;
-- 回滚自检：下面两句都要 0 行 / 23 行
-- SELECT count(*) FROM public.xinlan_process_operation WHERE rate_source LIKE '%锚点标定%';
-- SELECT count(*) FROM public.bak_xpop_rate_20260923;

-- ----------------------------------------------------------------------------
-- 5. 收尾（确认排产结果无误后再执行，别提前删）
-- ----------------------------------------------------------------------------
-- DROP TABLE IF EXISTS public.bak_xpop_rate_20260923;

-- ----------------------------------------------------------------------------
-- 6. 与后端的衔接
--   · schedule/service.py::_operation_minutes 优先用 rate_m_per_min：
--       if rate is not None and rate > 0 and quantity_unit in ('M','米'):
--           return max(1, overhead + ceil(quantity / Decimal(str(rate))))
--     所以改了节拍就等于改了这三道工序的工序时长，无需改代码、无需重启后端。
--   · description 里的「节拍 X 米/分」文案本轮不动；下次跑清洗+回写时，
--     14 段会按新系数重写 description（该列没进 xcmp），自动对齐。
--   · 若要让织造 12 行严格对齐 1,400 米/日（当前是 1,487~1,816，因这些订单
--     都是低纬密快品种），把第 1 节 OP-001 的 factor 换成 0.7322×3.93701=2.882 即可，
--     但那会把快品种的物理优势抹平，默认不这么改。
-- ============================================================================
