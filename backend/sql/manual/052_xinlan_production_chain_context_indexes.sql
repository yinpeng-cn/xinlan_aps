-- 生产链路确认后的订单摘要/历史快照查询索引。
-- 只增加读索引，幂等执行；适用于已有库和全新部署。

CREATE INDEX IF NOT EXISTS idx_xinlan_production_order_active_id
    ON public.xinlan_production_order (tenant_id, status, id)
    WHERE status <> 'CANCELLED';

CREATE INDEX IF NOT EXISTS idx_xinlan_sales_order_line_active_order
    ON public.xinlan_sales_order_line (tenant_id, id, status)
    WHERE status <> 'CANCELLED';

-- 摘要页和订单上下文都按审计快照中的订单号/轮次筛选最新记录。
CREATE INDEX IF NOT EXISTS idx_xinlan_schedule_audit_chain_order_round
    ON public.xinlan_schedule_change_audit
       (tenant_id, change_type, ((after_json ->> 'productionOrderNo')), ((after_json ->> 'round')), operated_at DESC, id DESC);

ANALYZE public.xinlan_production_order;
ANALYZE public.xinlan_sales_order_line;
ANALYZE public.xinlan_schedule_change_audit;
