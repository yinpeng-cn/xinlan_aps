-- 采购计划到货数量持久化补丁。
-- 可重复执行：已有字段时不报错，也不会修改现有采购计划的其它数据。
ALTER TABLE IF EXISTS public.xinlan_purchase_requirement
    ADD COLUMN IF NOT EXISTS received_qty NUMERIC(18, 3) NOT NULL DEFAULT 0;

COMMENT ON COLUMN public.xinlan_purchase_requirement.received_qty
    IS '采购计划已实际到货数量';
