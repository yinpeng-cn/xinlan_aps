-- ============================================================================
-- 087 · 清理「近 12 个月没有任何入库动作」的历史织轴（public + stg 同步删）
-- 目标库：xinlan_auxiliary_schedule
--
-- 口径（2026-11-13）：
--   · 候选 = public.xinlan_beam 里，其条码在 stg_raw_x_zhizaozhizhouguanli 的最后一次
--     RUKUSHIJIAN 早于 now()-12 个月（抽取窗口改近一年后不会再被抽回来的轴）。
--   · 保留：被产品排产参数（psp.beam_id）引用的轴；被任何排产任务（beam_id / beam_ids）引用的轴。
--   · 生命周期事件（public.xinlan_beam_lifecycle_event.beam_id 有 FK）随轴一起删。
--   · stg.stg_clean_beam / stg_raw_x_zhizaozhizhouguanli / stg_raw_x_beam_loom_link 同步删；
--     只删 public 不删 stg_raw 的话，下一轮清洗会把这些轴重建回 public。
--
-- 2026-11-13 生产执行：候选 40,933，删 40,394（psp 保留 539），台账 55,339 → 14,945；
--   stg_clean_beam −40,394，stg_raw −43,359。备份 /tmp/beam_before_087.sql。
--
-- 前置：已完成 pg_dump 备份；Node-RED 没有在跑（脚本持迁移同名 advisory lock）。
-- 跑法：psql -h 127.0.0.1 -p 5432 -U xinlan -d xinlan_auxiliary_schedule -v confirm=YES \
--        -f basic_framework-master/backend/sql/manual/087_xinlan_purge_historical_beam.sql
-- ============================================================================

\if :{?confirm}
\else
\echo 'ABORT: 需要 -v confirm=YES'
\quit
\endif

DROP TABLE IF EXISTS stg._purge_beam_087;

CREATE TABLE stg._purge_beam_087 AS
SELECT b.id, b.beam_code
  FROM public.xinlan_beam b
 WHERE NOT EXISTS (SELECT 1 FROM stg.stg_raw_x_zhizaozhizhouguanli r
                    WHERE upper(trim(r.zhizhoutiaoma)) = upper(trim(b.beam_code))
                      AND r.rukushijian >= now() - interval '12 months')
   AND NOT EXISTS (SELECT 1 FROM public.xinlan_product_scheduling_parameter p WHERE p.beam_id = b.id)
   AND NOT EXISTS (SELECT 1 FROM public.xinlan_schedule_task t
                    WHERE t.beam_id = b.id
                       OR t.beam_ids @> to_jsonb(b.id)
                       OR t.beam_ids @> to_jsonb(b.id::text));

SELECT count(*) AS 将删除 FROM stg._purge_beam_087;

BEGIN;
SET LOCAL statement_timeout = 0;

DO $$
BEGIN
    IF NOT pg_try_advisory_lock(hashtext('xinlan_aps_migration_99')) THEN
        RAISE EXCEPTION '迁移流程正在运行（advisory lock 被占用），本次退出';
    END IF;
END $$;

DO $$
BEGIN
    IF to_regclass('public.xinlan_beam_lifecycle_event') IS NOT NULL THEN
        DELETE FROM public.xinlan_beam_lifecycle_event
         WHERE beam_id IN (SELECT id FROM stg._purge_beam_087);
    END IF;
END $$;

DELETE FROM public.xinlan_beam WHERE id IN (SELECT id FROM stg._purge_beam_087);

DELETE FROM stg.stg_clean_beam c
 USING stg._purge_beam_087 o
 WHERE upper(trim(c.beam_code)) = upper(trim(o.beam_code));

DELETE FROM stg.stg_raw_x_zhizaozhizhouguanli r
 USING stg._purge_beam_087 o
 WHERE upper(trim(r.zhizhoutiaoma)) = upper(trim(o.beam_code));

DO $$
BEGIN
    IF to_regclass('stg.stg_raw_x_beam_loom_link') IS NOT NULL THEN
        DELETE FROM stg.stg_raw_x_beam_loom_link l
         WHERE upper(trim(l.beam_code)) IN (SELECT upper(trim(beam_code)) FROM stg._purge_beam_087);
    END IF;
END $$;

ANALYZE public.xinlan_beam;

COMMIT;

SELECT pg_advisory_unlock(hashtext('xinlan_aps_migration_99')) AS 已释放防重入锁;

DROP TABLE IF EXISTS stg._purge_beam_087;

SELECT 'public.xinlan_beam' AS 表, count(*) AS 行数 FROM public.xinlan_beam
UNION ALL SELECT 'stg.stg_clean_beam', count(*) FROM stg.stg_clean_beam
UNION ALL SELECT 'stg.stg_raw_x_zhizaozhizhouguanli', count(*) FROM stg.stg_raw_x_zhizaozhizhouguanli;
