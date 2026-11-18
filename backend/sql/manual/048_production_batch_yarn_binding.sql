-- 生产批次原纱快照。
-- 订单工艺卡来自 ERP X_CUSTOMORDERDETAIL 的 JINSHAMEMO/WEISHAMEMO 及用量字段。
-- 链路首次生成时固化到批次，避免后续产品 BOM 或当前排产参数变化影响已生成链路。

BEGIN;

ALTER TABLE public.xinlan_production_batch
  ADD COLUMN IF NOT EXISTS selected_yarns jsonb,
  ADD COLUMN IF NOT EXISTS yarn_selection_fixed_at timestamptz;

CREATE INDEX IF NOT EXISTS idx_xinlan_production_batch_yarn_selection
  ON public.xinlan_production_batch (tenant_id, yarn_selection_fixed_at)
  WHERE selected_yarns IS NOT NULL;

COMMIT;
