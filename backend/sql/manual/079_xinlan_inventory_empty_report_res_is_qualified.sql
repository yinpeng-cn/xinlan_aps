-- Oracle SRM_WMS_YARNINDTL.REPORT_RES 在本厂数据中为空。
-- 空值不是待检验，不应转换为 PENDING；只有明确“不合格”才阻断库存。
-- 先备份，再同步 stg/public 中由 WMS 入库明细形成的库存批次。

BEGIN;

CREATE TABLE IF NOT EXISTS public.bak_xinlan_inventory_quality_20261113 AS
SELECT *
FROM public.xinlan_inventory_lot
WHERE tenant_id = '1'
  AND source_system = 'WMS';

WITH quality AS (
    SELECT upper(trim(barcode)) AS lot_no,
           CASE WHEN bool_or(report_res LIKE '%不合格%')
                THEN 'UNQUALIFIED' ELSE 'QUALIFIED' END AS quality_status
    FROM stg.stg_raw_srm_wms_yarnindtl
    WHERE nullif(trim(barcode), '') IS NOT NULL
    GROUP BY upper(trim(barcode))
)
UPDATE public.xinlan_inventory_lot lot
SET quality_status = q.quality_status,
    updated_time = CURRENT_TIMESTAMP
FROM quality q
WHERE lot.tenant_id = '1'
  AND lot.source_system = 'WMS'
  AND upper(trim(lot.lot_no)) = q.lot_no;

UPDATE stg.stg_clean_inventory_lot lot
SET quality_status = q.quality_status,
    updated_time = CURRENT_TIMESTAMP
FROM (
    SELECT upper(trim(barcode)) AS lot_no,
           CASE WHEN bool_or(report_res LIKE '%不合格%')
                THEN 'UNQUALIFIED' ELSE 'QUALIFIED' END AS quality_status
    FROM stg.stg_raw_srm_wms_yarnindtl
    WHERE nullif(trim(barcode), '') IS NOT NULL
    GROUP BY upper(trim(barcode))
) q
WHERE upper(trim(lot.lot_no)) = q.lot_no;

COMMIT;

SELECT source_system, status, quality_status, count(*) AS rows
FROM public.xinlan_inventory_lot
WHERE tenant_id = '1'
GROUP BY source_system, status, quality_status
ORDER BY source_system, status, quality_status;
