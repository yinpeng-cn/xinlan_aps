-- 纱线领料产品级精确关联
-- Oracle BATCHNO 是 WMS 缸号，只做来源追溯；不与 PG 生产批次号比较。
-- 冲抵粒度：订单主单号 + Oracle PO_ITEM 产品号 + 纱线物料编码。
BEGIN;

ALTER TABLE public.xinlan_inventory_lot
    ADD COLUMN IF NOT EXISTS source_order_no varchar(64),
    ADD COLUMN IF NOT EXISTS source_product_no varchar(64),
    ADD COLUMN IF NOT EXISTS source_wms_batch_no varchar(64);

ALTER TABLE stg.stg_clean_inventory_lot
    ADD COLUMN IF NOT EXISTS source_order_no varchar(64),
    ADD COLUMN IF NOT EXISTS source_product_no varchar(64),
    ADD COLUMN IF NOT EXISTS source_wms_batch_no varchar(64);

CREATE INDEX IF NOT EXISTS idx_xinlan_inventory_pick_product
    ON public.xinlan_inventory_lot
       (tenant_id, source_system, source_order_no, source_product_no, material_id);

COMMENT ON COLUMN public.xinlan_inventory_lot.source_order_no
    IS 'WMS领料来源订单号 ← COCO_SCM.SRM_WMS_YARNOUT.PO';
COMMENT ON COLUMN public.xinlan_inventory_lot.source_product_no
    IS 'WMS领料来源产品号 ← COCO_SCM.SRM_WMS_YARNOUT.PO_ITEM；用于产品级冲抵';
COMMENT ON COLUMN public.xinlan_inventory_lot.source_wms_batch_no
    IS 'WMS来源缸号 ← COCO_SCM.SRM_WMS_YARNOUT.BATCHNO；不是PG生产批次号，不参与批次匹配';

COMMIT;
