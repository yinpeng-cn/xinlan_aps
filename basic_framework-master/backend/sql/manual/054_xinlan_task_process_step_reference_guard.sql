-- Install once before importing the updated Node-RED flow. Idempotent; existing dangling rows are not validated.
-- APS_PROCESS_ROUTE_GUARD_V1_BEGIN
-- 本文件可单独执行，仅安装引用保护；完整回写仍由 Node-RED 运行。
-- 只新增约束，不追溯校验旧悬空引用；既有坏数据仍须独立审计修复。
-- 首次安装短锁等待；拿不到锁报错退出，下次空闲时重试，不长时间堵住排产。
BEGIN;
DO $$
DECLARE old_timeout text := current_setting('lock_timeout');
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid='public.xinlan_schedule_task'::regclass
          AND conname='fk_aps_task_process_step'
          AND contype='f'
          AND confrelid='public.xinlan_process_operation'::regclass
    ) THEN
        PERFORM set_config('lock_timeout','1s',true);
        ALTER TABLE public.xinlan_schedule_task
          ADD CONSTRAINT fk_aps_task_process_step
          FOREIGN KEY (process_operation_id)
          REFERENCES public.xinlan_process_operation(id)
          ON DELETE RESTRICT NOT VALID;
        PERFORM set_config('lock_timeout',old_timeout,true);
    END IF;
END $$;
-- 立即释放首次 DDL 锁；下面的装载与清理在同一个新事务中完成。
COMMIT;
