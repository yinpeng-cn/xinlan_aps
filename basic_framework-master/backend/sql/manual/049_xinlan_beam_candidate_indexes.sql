-- 织轴候选查询优化：排产按状态/预计了机时间预筛选，避免每条链路加载全量织轴台账。
-- 仅创建索引，不修改业务数据。
CREATE INDEX IF NOT EXISTS idx_xinlan_beam_tenant_status_id
    ON public.xinlan_beam (tenant_id, status, id);

CREATE INDEX IF NOT EXISTS idx_xinlan_beam_tenant_expected_off
    ON public.xinlan_beam (tenant_id, expected_off_machine_at, id)
    WHERE expected_off_machine_at IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_xinlan_schedule_task_beam_ids_gin
    ON public.xinlan_schedule_task USING gin (beam_ids)
    WHERE beam_ids IS NOT NULL AND beam_ids <> '[]'::jsonb;
