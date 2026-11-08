-- 多轮生产批次确认的审计查询与总览查询索引。
-- 每一轮确认都允许使用相同 plan_id；历史唯一性由 after_json.round
-- 和当前批次链路状态保证，不能建立 (tenant_id, plan_id, change_type) 唯一约束。
CREATE INDEX IF NOT EXISTS idx_xinlan_chain_audit_order_round
    ON public.xinlan_schedule_change_audit (
        tenant_id,
        change_type,
        ((after_json ->> 'productionOrderNo')),
        operated_at,
        id
    );

CREATE INDEX IF NOT EXISTS idx_xinlan_chain_audit_plan_type
    ON public.xinlan_schedule_change_audit (
        tenant_id,
        plan_id,
        change_type,
        operated_at,
        id
    );
