-- ==========================================
-- 046_xinlan_perf_indexes.sql
-- 目的：Oracle 全量迁移到 PG 之后，页面首屏要等两三分钟（/xinlan/beams 761 kB / 1.2 分钟、
--       /xinlan/yarn/dashboard 1.22 分钟、/xinlan/workshop-calendars 被四个模块各拉一次）。
--       根因是任务表按 lock_state 取数没有任何可用索引，每条 SQL 都在十几万行上全表扫，
--       10 个连接的池被前两个慢查询占满，后面的接口（包括 /process-routes/{id}/operations）
--       全部排队，于是表现为「页面打不开 / 没有响应」。
-- 用法：在服务器上对着**线上应用实际连的那个库**执行，分三步：先跑 A 取证、再跑 B 建索引、最后跑 C 复测。
--       psql "host=... dbname=... user=..." -f 046_xinlan_perf_indexes.sql
-- 注意：B 段用 CREATE INDEX CONCURRENTLY，**不能放进事务**。psql 默认逐条自动提交，直接执行即可；
--       不要加 --single-transaction，也不要 BEGIN;...COMMIT; 包起来。
-- ==========================================

\set ON_ERROR_STOP off
-- 线上租户号；多租户部署时改成实际值（A0 会列出所有租户和任务数）
\set tenant '1'


-- ==========================================
-- A. 取证（全部只读，可反复执行）
-- ==========================================

-- A0. 各租户的任务量，确认 :tenant 取对了
SELECT tenant_id,
       COUNT(*) AS tasks,
       COUNT(*) FILTER (WHERE lock_state = 'LOCKED') AS locked_tasks
FROM public.xinlan_schedule_task
GROUP BY tenant_id
ORDER BY tasks DESC;

-- A1. 最大的 15 张 xinlan 表（行数 + 占用），决定后面该先看哪张表
SELECT c.relname                                   AS table_name,
       to_char(c.reltuples::bigint, 'FM999,999,999') AS est_rows,
       pg_size_pretty(pg_total_relation_size(c.oid)) AS total_size
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public'
  AND c.relkind = 'r'
  AND c.relname LIKE 'xinlan_%'
ORDER BY pg_total_relation_size(c.oid) DESC
LIMIT 15;

-- A2. 哪些表在被大量顺序扫描（缺索引的直接信号；seq_tup_read 越大越该建索引）
SELECT relname,
       seq_scan,
       to_char(seq_tup_read, 'FM999,999,999,999') AS seq_tup_read,
       idx_scan,
       n_live_tup
FROM pg_stat_user_tables
WHERE relname LIKE 'xinlan_%'
ORDER BY seq_tup_read DESC
LIMIT 20;

-- A3. 这三张表当前的索引清单（B 段建完之后可以再跑一次对比）
SELECT tablename, indexdef
FROM pg_indexes
WHERE schemaname = 'public'
  AND tablename IN ('xinlan_schedule_task',
                    'xinlan_resource_calendar',
                    'xinlan_resource_reservation')
ORDER BY tablename, indexname;

-- A4. 建索引前的 beams 台账占用查询（就是页面卡住的那条）。整段执行，记下 Execution Time
EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)
WITH locked AS (
    SELECT t.beam_id, t.beam_ids, t.batch_id, t.start_at, t.end_at
    FROM public.xinlan_schedule_task t
    WHERE t.tenant_id = :'tenant'
      AND t.lock_state = 'LOCKED'
),
spans AS (
    SELECT locked.beam_id, locked.batch_id, locked.start_at, locked.end_at
    FROM locked
    WHERE locked.beam_id = ANY(SELECT id FROM public.xinlan_beam WHERE tenant_id = :'tenant')
    UNION
    SELECT expanded.beam_id, array_rows.batch_id, array_rows.start_at, array_rows.end_at
    FROM (
        SELECT locked.batch_id, locked.start_at, locked.end_at, locked.beam_ids
        FROM locked
        WHERE jsonb_typeof(locked.beam_ids) = 'array'
          AND locked.beam_ids <> '[]'::jsonb
    ) array_rows
    CROSS JOIN LATERAL jsonb_array_elements_text(array_rows.beam_ids) AS elem(value)
    CROSS JOIN LATERAL (SELECT elem.value::bigint AS beam_id) expanded
    WHERE expanded.beam_id = ANY(SELECT id FROM public.xinlan_beam WHERE tenant_id = :'tenant')
)
SELECT s.beam_id, s.batch_id, b.batch_no, po.production_order_no,
       MIN(s.start_at) AS start_at, MAX(s.end_at) AS end_at
FROM spans s
LEFT JOIN public.xinlan_production_batch b
  ON b.tenant_id = :'tenant' AND b.id = s.batch_id
LEFT JOIN public.xinlan_production_order po
  ON po.tenant_id = :'tenant' AND po.id = b.production_order_id
GROUP BY s.beam_id, s.batch_id, b.batch_no, po.production_order_no
ORDER BY s.beam_id, start_at;


-- ==========================================
-- B. 建索引（逐条自动提交；单条约几十秒到几分钟，取决于表大小）
-- ==========================================

-- B1. 织轴台账「当前上机/下一计划」：任务表按租户 + 锁定态 + 单轴列取数。
--     前缀 (tenant_id, lock_state) 同时服务下面按 start_at 的预测查询之外的多轴分支。
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_task_locked_beam
    ON public.xinlan_schedule_task (tenant_id, lock_state, beam_id);

-- B2. 织轴需求预测：窗口内未来锁定任务，按 (tenant_id, lock_state, start_at) 走范围扫描。
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_task_locked_start
    ON public.xinlan_schedule_task (tenant_id, lock_state, start_at);

-- B3. 现有的 idx_xinlan_schedule_task_plan 前缀是 plan_id，按批次反查任务时仍在全表扫
--     （production_batch / readiness 多处 batch_id = ANY(...)）。
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_task_batch
    ON public.xinlan_schedule_task (tenant_id, batch_id);

-- B4. 车间日历每次新增/修改都会先按 source_version 删掉上一版展开出的设备级日历行；
--     日历扇出到每台设备后行数会到 设备数 × 日历条数 级别，没有索引就是一次全表扫。
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_calendar_source_tag
    ON public.xinlan_resource_calendar (tenant_id, source_version);

-- B5. 钢筘占用/释放按 resource_code 反查预占，现有 (tenant_id, status, resource_type) 不含编号列。
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_reservation_resource_code
    ON public.xinlan_resource_reservation (tenant_id, resource_type, resource_code, status);

-- B6.（暂不执行）beam_ids 的 GIN 索引。当前所有查询都没有用 @>，建了只会拖慢写入；
--     等哪天把多轴分支改成 jsonb 包含查询再打开这两行。
-- CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_task_beam_ids_gin
--     ON public.xinlan_schedule_task USING gin (beam_ids jsonb_path_ops) WHERE lock_state = 'LOCKED';


-- ==========================================
-- C. 复测
-- ==========================================

-- C1. 让统计信息立刻跟上（CONCURRENTLY 不阻塞写，但建完当天优化器还需要新统计）
ANALYZE public.xinlan_schedule_task;
ANALYZE public.xinlan_resource_calendar;
ANALYZE public.xinlan_resource_reservation;

-- C2. 重跑 A3 + A4。期望：A4 里 xinlan_schedule_task 不再出现 Seq Scan，
--     取而代之的是 Index Scan / Bitmap Heap Scan using idx_xinlan_task_locked_*；
--     Execution Time 从几十秒降到几百毫秒以内。

-- C3. 有没有半途失败留下的 INVALID 索引（CONCURRENTLY 失败会留壳，必须删掉重建）
SELECT n.nspname AS schema, c.relname AS index_name
FROM pg_index i
JOIN pg_class c ON c.oid = i.indexrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE NOT i.indisvalid;
-- 若有结果：DROP INDEX CONCURRENTLY <index_name>; 再重跑对应的 B 段语句。


-- ==========================================
-- D. 回滚（只在需要撤销时手动执行）
-- ==========================================
-- DROP INDEX CONCURRENTLY IF EXISTS public.idx_xinlan_task_locked_beam;
-- DROP INDEX CONCURRENTLY IF EXISTS public.idx_xinlan_task_locked_start;
-- DROP INDEX CONCURRENTLY IF EXISTS public.idx_xinlan_task_batch;
-- DROP INDEX CONCURRENTLY IF EXISTS public.idx_xinlan_calendar_source_tag;
-- DROP INDEX CONCURRENTLY IF EXISTS public.idx_xinlan_reservation_resource_code;
