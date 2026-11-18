-- Oracle 整理/工艺计划号与 APS 生产批次号分离
-- source_plan_no 保存 ERP X_CRAFT_ZHENGLIPLANNEW.PLANID 等外部计划号；
-- batch_no 只能使用 APS 生产批次编号 PB-订单号-P序号。
BEGIN;
ALTER TABLE stg.stg_clean_production_batch
  ADD COLUMN IF NOT EXISTS source_plan_no varchar(128);
ALTER TABLE public.xinlan_production_batch
  ADD COLUMN IF NOT EXISTS source_plan_no varchar(128);

CREATE INDEX IF NOT EXISTS idx_xinlan_production_batch_source_plan
  ON public.xinlan_production_batch (tenant_id, source_plan_no);
COMMIT;
