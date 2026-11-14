-- 生产订单级排产交期。
-- planning_due_date 来自云端拆单的销售承诺交期；不修改 xinlan_sales_order.promised_date，
-- 因此订单产品页面、原始订单和 MES 下发仍使用 ERP 原始交期。
ALTER TABLE public.xinlan_production_order
  ADD COLUMN IF NOT EXISTS planning_due_date date;

CREATE INDEX IF NOT EXISTS idx_xinlan_production_order_planning_due
  ON public.xinlan_production_order (tenant_id, planning_due_date, id);
