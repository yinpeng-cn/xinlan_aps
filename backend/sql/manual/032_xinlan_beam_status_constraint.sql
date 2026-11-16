-- ============================================================================
-- 鑫兰辅助排程 · 032：织轴状态枚举放宽到页面口径（public.xinlan_beam）
-- 目标库：xinlan_auxiliary_schedule
--
-- 背景：活库 constraint xinlan_beam_status_check 只允许 5 个值
--       （AVAILABLE/OCCUPIED/MAINTENANCE/SCRAPPED/MOUNTING），但织轴管理页
--       「初始状态」下拉与状态筛选是 6 个业务态，warp-beam.js 的
--       backendBeamStatus 映射为：
--         空轴→AVAILABLE  染色中→DYEING  满轴→FULL
--         上织机中→MOUNTING  使用中→OCCUPIED  了机待周转→TURNAROUND
--       其中 DYEING / FULL / TURNAROUND 三项落库即 500
--       （sqlalchemy IntegrityError: violates check constraint）。
--
-- 证据该约束是历史遗留、不是有意收口：
--   · 排产侧 app/plugin/module_xinlan/schedule/service.py 只写 MOUNTING/AVAILABLE，
--     其注释明写「人工维护的染色中/满轴等状态不动」——即依赖这三个状态存在；
--   · 仓库内没有任何 SQL 定义过该约束（002_xinlan_public_dev_init.sql 的种子
--     行只用 OCCUPIED/AVAILABLE），只有活库有。
--
-- 口径：按业务真实在制状态放宽为 8 值，保留原有 5 个不删（避免存量行违约）。
-- 本脚本可重复执行（DROP ... IF EXISTS 后重建）。
-- ============================================================================

BEGIN;

ALTER TABLE public.xinlan_beam DROP CONSTRAINT IF EXISTS xinlan_beam_status_check;

ALTER TABLE public.xinlan_beam
    ADD CONSTRAINT xinlan_beam_status_check CHECK (
        status::text = ANY (ARRAY[
            'AVAILABLE',    -- 空轴
            'DYEING',       -- 染色中
            'FULL',         -- 满轴
            'MOUNTING',     -- 上织机中
            'OCCUPIED',     -- 使用中
            'TURNAROUND',   -- 了机待周转
            'MAINTENANCE',  -- 保养
            'SCRAPPED'      -- 报废
        ]::text[])
    );

COMMIT;

-- ----------------------------------------------------------------------------
-- 复核（只读）：约束定义 + 现有取值分布
-- ----------------------------------------------------------------------------
SELECT con.conname, pg_get_constraintdef(con.oid) AS 定义
  FROM pg_constraint con
  JOIN pg_class rel ON rel.oid = con.conrelid
  JOIN pg_namespace ns ON ns.oid = rel.relnamespace
 WHERE ns.nspname = 'public' AND rel.relname = 'xinlan_beam' AND con.contype = 'c'
 ORDER BY con.conname;

SELECT status, count(*) AS 行数 FROM public.xinlan_beam GROUP BY status ORDER BY 2 DESC;
