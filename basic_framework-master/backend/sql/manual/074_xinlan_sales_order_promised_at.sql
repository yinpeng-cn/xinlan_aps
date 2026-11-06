BEGIN;
ALTER TABLE public.xinlan_sales_order ADD COLUMN IF NOT EXISTS promised_at timestamptz;
COMMENT ON COLUMN public.xinlan_sales_order.promised_at IS '具体交期时间；为空时按 promised_date 当日北京时间00:00';
COMMIT;
