-- 修复早期重复点击到货造成的异常数量，并补充部分到货状态约束。
-- 只把已到货数量限制在采购数量以内，不影响采购数量和其它业务字段。
UPDATE public.xinlan_purchase_requirement
SET received_qty = LEAST(received_qty, suggested_purchase_qty)
WHERE received_qty > suggested_purchase_qty;

UPDATE public.xinlan_purchase_requirement
SET status = 'RECEIVED'
WHERE received_qty >= suggested_purchase_qty
  AND suggested_purchase_qty > 0
  AND status = 'PART_RECEIVED';

ALTER TABLE public.xinlan_purchase_requirement
DROP CONSTRAINT IF EXISTS xinlan_purchase_requirement_status_check;

ALTER TABLE public.xinlan_purchase_requirement
ADD CONSTRAINT xinlan_purchase_requirement_status_check
CHECK (status IN ('PROPOSED', 'CONFIRMED', 'SENT', 'PART_RECEIVED', 'RECEIVED', 'CANCELLED'));
