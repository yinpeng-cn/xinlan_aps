-- 086 · 一次性清理：命中五值闸门的历史工艺路线
-- 口径（2026-11-12 用户拍板）：明细 STATUS ∈ 已排产/生产中/已关闭/关闭/生产完成 的路线视为闸门命中。
--   无下游引用的：删工序前后关系、排产参数、工序，再删路线；
--   被任务/批次/订单绑定等引用的：保留，仅置 INACTIVE，并列入报告人工处理。
-- 前置：Node-RED 没有在跑（脚本持迁移同名 advisory lock，抢不到即报错退出）。
-- 跑法：
--   psql -h 127.0.0.1 -p 5432 -U xinlan -d xinlan_auxiliary_schedule -v ON_ERROR_STOP=1 \
--        -v confirm=YES -f basic_framework-master/backend/sql/manual/086_xinlan_purge_gated_process_route.sql
-- 不改抽取水位；下一次全流程按新闸门重建清洗层，不会把这些路线再插回来。
-- 幂等：已删的路线不再命中；重复执行只处理新出现的命中行。

\if :{?confirm}
\else
\echo 'ABORT: 需要 -v confirm=YES'
\quit
\endif

BEGIN;
SET LOCAL statement_timeout = 0;
SET LOCAL lock_timeout = '30s';

DO $$
BEGIN
    IF NOT pg_try_advisory_lock(hashtext('xinlan_aps_migration_99')) THEN
        RAISE EXCEPTION '迁移流程正在运行（advisory lock 被占用），本次退出';
    END IF;
END $$;

CREATE TEMP TABLE _gated_route ON COMMIT DROP AS
SELECT pr.id, pr.route_code, pr.source_version
  FROM public.xinlan_process_route pr
  JOIN stg.aps_order_detail d ON TRIM(d.idkey) = TRIM(pr.source_version)
 WHERE pr.source_system = 'ERP'
   AND TRIM(COALESCE(d.status,'')) IN ('已排产','生产中','已关闭','关闭','生产完成');

ALTER TABLE _gated_route ADD COLUMN keep boolean NOT NULL DEFAULT false;
ALTER TABLE _gated_route ADD COLUMN keep_by text;

DO $$
DECLARE t text;
BEGIN
    FOR t IN
        SELECT c.relname
          FROM pg_class c
          JOIN pg_namespace n ON n.oid = c.relnamespace
          JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'route_id'
                             AND a.attnum > 0 AND NOT a.attisdropped
         WHERE n.nspname = 'public'
           AND c.relkind IN ('r','p')
           AND c.relname NOT IN ('xinlan_process_route','xinlan_process_operation',
                                 'xinlan_product_scheduling_parameter',
                                 'xinlan_process_operation_precedence')
    LOOP
        EXECUTE format(
            'UPDATE _gated_route g SET keep = true, keep_by = %L
              WHERE NOT g.keep AND EXISTS (SELECT 1 FROM public.%I x WHERE x.route_id = g.id)',
            t, t);
    END LOOP;

    UPDATE _gated_route g SET keep = true, keep_by = 'xinlan_schedule_task'
     WHERE NOT g.keep
       AND EXISTS (SELECT 1 FROM public.xinlan_process_operation po
                     JOIN public.xinlan_schedule_task t ON t.process_operation_id = po.id
                    WHERE po.route_id = g.id);
END $$;

DO $$
BEGIN
    IF to_regclass('public.xinlan_product_scheduling_parameter') IS NOT NULL THEN
        DELETE FROM public.xinlan_product_scheduling_parameter ps
         USING _gated_route g
         WHERE ps.route_id = g.id AND NOT g.keep;
    END IF;
    IF to_regclass('public.xinlan_process_operation_precedence') IS NOT NULL THEN
        DELETE FROM public.xinlan_process_operation_precedence x
         USING _gated_route g
         WHERE x.route_id = g.id AND NOT g.keep;
    END IF;
END $$;

DELETE FROM public.xinlan_process_operation po
 USING _gated_route g
 WHERE po.route_id = g.id AND NOT g.keep;

DELETE FROM public.xinlan_process_route pr
 USING _gated_route g
 WHERE pr.id = g.id AND NOT g.keep;

UPDATE public.xinlan_process_route pr
   SET status = 'INACTIVE', updated_time = CURRENT_TIMESTAMP
  FROM _gated_route g
 WHERE pr.id = g.id AND g.keep AND pr.status <> 'INACTIVE';

SELECT '命中五值闸门路线' AS 项目, count(*)::text AS 值 FROM _gated_route
UNION ALL SELECT '已清理（删路线）', count(*)::text FROM _gated_route WHERE NOT keep
UNION ALL SELECT '有引用保留（置停用）', count(*)::text FROM _gated_route WHERE keep;

SELECT keep_by AS 引用来源, count(*) AS 保留路线数
  FROM _gated_route WHERE keep GROUP BY keep_by ORDER BY 2 DESC;

SELECT id, route_code, source_version
  FROM _gated_route WHERE keep ORDER BY id LIMIT 20;

COMMIT;

SELECT pg_advisory_unlock(hashtext('xinlan_aps_migration_99')) AS 已释放防重入锁;

SELECT 'public.xinlan_process_route' AS 表, count(*) AS 行数,
       count(*) FILTER (WHERE status = 'INACTIVE') AS 已停用
  FROM public.xinlan_process_route
UNION ALL
SELECT 'public.xinlan_process_operation', count(*), NULL::bigint FROM public.xinlan_process_operation;
