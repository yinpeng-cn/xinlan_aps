\set ON_ERROR_STOP on
\pset pager off
BEGIN READ ONLY;
SET LOCAL statement_timeout='10s';

-- NOT VALID 是预期值：保护新增/变更引用，不在安装时扫描历史坏数据。
SELECT conname,convalidated,pg_get_constraintdef(oid) AS definition
FROM pg_constraint
WHERE conrelid='public.xinlan_schedule_task'::regclass
  AND conname='fk_aps_task_process_step';

SELECT t.plan_id,count(*) AS dangling_tasks,
       (array_agg(t.id ORDER BY t.id))[1:20] AS sample_task_ids
FROM public.xinlan_schedule_task t
WHERE t.process_operation_id IS NOT NULL
  AND NOT EXISTS (
    SELECT 1 FROM public.xinlan_process_operation po
    WHERE po.id=t.process_operation_id AND po.tenant_id=t.tenant_id)
GROUP BY t.plan_id ORDER BY t.plan_id;

SELECT id,finished_at,status,rejected_rows,error_detail
FROM stg.etl_log
WHERE table_name='(21_route_reference_guard)'
ORDER BY id DESC LIMIT 10;
ROLLBACK;
