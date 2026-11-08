-- Yarn policies are APS-owned; ERP snapshots must never overwrite manual settings.
BEGIN;
CREATE TABLE IF NOT EXISTS public.xinlan_yarn_inventory_policy (
    tenant_id varchar(32) NOT NULL,
    material_id bigint NOT NULL,
    safety_stock numeric(18,3),
    purchase_lead_days integer NOT NULL DEFAULT 7 CHECK (purchase_lead_days BETWEEN 1 AND 3650),
    version integer NOT NULL DEFAULT 1,
    change_logs jsonb NOT NULL DEFAULT '[]',
    PRIMARY KEY (tenant_id, material_id),
    CHECK (safety_stock IS NULL OR safety_stock >= 0)
);
ALTER TABLE public.xinlan_leftover_yarn_lot ADD COLUMN IF NOT EXISTS source_system varchar(32);
ALTER TABLE public.xinlan_leftover_yarn_lot ADD COLUMN IF NOT EXISTS source_reference varchar(255);
ALTER TABLE public.xinlan_leftover_yarn_lot ADD COLUMN IF NOT EXISTS source_order_no varchar(255);
DO $$ BEGIN
    IF to_regclass('stg.stg_clean_leftover_yarn_lot') IS NOT NULL THEN
        ALTER TABLE stg.stg_clean_leftover_yarn_lot ADD COLUMN IF NOT EXISTS source_system varchar(32);
        ALTER TABLE stg.stg_clean_leftover_yarn_lot ADD COLUMN IF NOT EXISTS source_reference varchar(255);
        ALTER TABLE stg.stg_clean_leftover_yarn_lot ADD COLUMN IF NOT EXISTS source_order_no varchar(255);
        -- These exact LY-code rows were generated from ordinary warehouse balances,
        -- not return documents. Retain records but exclude them from reusable scraps.
        UPDATE public.xinlan_leftover_yarn_lot p
           SET source_system='WMS_BALANCE', source_reference=p.leftover_lot_no
          FROM public.xinlan_material m, stg.stg_clean_leftover_yarn_lot c,
               stg.stg_clean_material cm
         WHERE p.tenant_id=m.tenant_id AND p.material_id=m.id
           AND c.tenant_id=p.tenant_id AND c.material_id=cm.id AND cm.tenant_id=c.tenant_id
           AND cm.material_code=m.material_code AND c.leftover_lot_no=p.leftover_lot_no
           AND p.leftover_lot_no='LY-'||m.material_code AND c.quantity=p.quantity
           AND p.warehouse_code IS NULL AND p.location_code IS NULL AND p.source_system IS NULL;
        UPDATE stg.stg_clean_leftover_yarn_lot c
           SET source_system='WMS_BALANCE', source_reference=c.leftover_lot_no
          FROM stg.stg_clean_material m
         WHERE m.tenant_id=c.tenant_id AND m.id=c.material_id
           AND c.leftover_lot_no='LY-'||m.material_code AND c.source_system IS NULL;
    END IF;
END $$;
DO $$ BEGIN
    IF to_regclass('stg.stg_raw_srm_wms_yarnindtl') IS NOT NULL THEN
        WITH inspected AS (
            SELECT upper(trim(barcode)) lot_no,upper(trim(yarnstyle)) code,
                   CASE WHEN bool_or(report_res LIKE '%不合格%') THEN 'UNQUALIFIED'
                        WHEN bool_and(coalesce(trim(report_res),'') IN ('合格','QUALIFIED','A'))
                        THEN 'QUALIFIED' ELSE 'PENDING' END quality
              FROM stg.stg_raw_srm_wms_yarnindtl GROUP BY 1,2
        )
        UPDATE public.xinlan_inventory_lot p SET quality_status=i.quality
          FROM inspected i,public.xinlan_material m
         WHERE p.tenant_id=m.tenant_id AND p.material_id=m.id
           AND p.source_system='WMS' AND p.lot_no=i.lot_no AND m.material_code=i.code;
    END IF;
END $$;
COMMIT;
