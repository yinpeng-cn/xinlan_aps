-- 089_xinlan_performance_snapshots.sql
-- 设备执行状态与纱线看板缓存：在线接口只读轻量汇总，不扫描 stg 原始表。
-- 由 Node-RED/后台定时任务在抽取清洗成功后刷新。

CREATE TABLE IF NOT EXISTS public.xinlan_machine_execution_snapshot (
    id BIGSERIAL PRIMARY KEY,
    tenant_id VARCHAR(32) NOT NULL,
    machine_id BIGINT NOT NULL,
    machine_code VARCHAR(64) NOT NULL,
    state VARCHAR(20) NOT NULL,
    source VARCHAR(64),
    source_id VARCHAR(128),
    source_status VARCHAR(64),
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    observed_at TIMESTAMPTZ,
    expected_release_at TIMESTAMPTZ,
    reason VARCHAR(512),
    evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    synced_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version INTEGER NOT NULL DEFAULT 1,
    CONSTRAINT uk_xinlan_machine_execution_snapshot
        UNIQUE (tenant_id, machine_id)
);

COMMENT ON TABLE public.xinlan_machine_execution_snapshot IS
    '设备当前执行状态快照；页面负荷接口只读此表，不在线扫描 stg 原始表';

CREATE INDEX IF NOT EXISTS idx_xinlan_machine_execution_snapshot_state
    ON public.xinlan_machine_execution_snapshot (tenant_id, state, observed_at);

CREATE INDEX IF NOT EXISTS idx_xinlan_machine_execution_snapshot_code
    ON public.xinlan_machine_execution_snapshot (tenant_id, machine_code);

CREATE TABLE IF NOT EXISTS public.xinlan_yarn_dashboard_cache (
    id BIGSERIAL PRIMARY KEY,
    tenant_id VARCHAR(32) NOT NULL,
    payload JSONB NOT NULL,
    source_watermark VARCHAR(128),
    refreshed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    version INTEGER NOT NULL DEFAULT 1,
    CONSTRAINT uk_xinlan_yarn_dashboard_cache UNIQUE (tenant_id)
);

COMMENT ON TABLE public.xinlan_yarn_dashboard_cache IS
    '纱线看板定时汇总缓存；页面读取此表，刷新任务负责重算 payload';

CREATE INDEX IF NOT EXISTS idx_xinlan_yarn_dashboard_cache_refresh
    ON public.xinlan_yarn_dashboard_cache (tenant_id, refreshed_at);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_schedule_plan_tenant_status_id
    ON public.xinlan_schedule_plan (tenant_id, status, id);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_schedule_task_tenant_machine_time
    ON public.xinlan_schedule_task (tenant_id, machine_id, start_at, end_at)
    WHERE machine_id IS NOT NULL
      AND status NOT IN ('CANCELLED', 'CANCELED', 'COMPLETED', 'FINISHED');

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_schedule_task_tenant_plan
    ON public.xinlan_schedule_task (tenant_id, plan_id);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_schedule_segment_tenant_task
    ON public.xinlan_schedule_task_segment (tenant_id, task_id);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_resource_reservation_machine_time
    ON public.xinlan_resource_reservation
        (tenant_id, resource_type, resource_code, reserved_from, reserved_to)
    WHERE status NOT IN ('CANCELLED', 'CANCELED', 'RELEASED');

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_resource_calendar_machine_time
    ON public.xinlan_resource_calendar
        (tenant_id, resource_type, resource_code, start_at, end_at);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_equipment_fault_machine_time
    ON public.xinlan_equipment_fault
        (tenant_id, machine_id, fault_at, actual_recover_at);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_machine_tenant_workshop
    ON public.xinlan_machine (tenant_id, workshop_id);

