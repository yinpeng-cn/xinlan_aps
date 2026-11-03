-- 2026-11-03: preplanning order detail identity + CSV export audit.
BEGIN;
SET LOCAL lock_timeout='5s';
ALTER TABLE public.xinlan_original_order ADD COLUMN IF NOT EXISTS source_detail_key varchar(100);
ALTER TABLE public.xinlan_sales_order_line ADD COLUMN IF NOT EXISTS source_detail_key varchar(100);
ALTER TABLE stg.stg_clean_original_order ADD COLUMN IF NOT EXISTS source_detail_key varchar(100);
ALTER TABLE stg.stg_clean_sales_order_line ADD COLUMN IF NOT EXISTS source_detail_key varchar(100);
ALTER TABLE stg.stg_raw_x_customorder ADD COLUMN IF NOT EXISTS popo_type varchar(50);
ALTER TABLE stg.stg_raw_x_customorderdetail ADD COLUMN IF NOT EXISTS craftcode varchar(200);
ALTER TABLE stg.stg_raw_x_customorderdetail ADD COLUMN IF NOT EXISTS zhizhou varchar(50);
CREATE INDEX IF NOT EXISTS idx_aps_header_orderno_exact ON stg.stg_raw_x_customorder(upper(trim(orderno)));
CREATE INDEX IF NOT EXISTS idx_aps_detail_idkey_exact ON stg.stg_raw_x_customorderdetail(trim(idkey));
CREATE OR REPLACE VIEW stg.aps_order_detail AS
 SELECT d.* FROM stg.stg_raw_x_customorderdetail d
 WHERE nullif(trim(d.idkey),'') IS NOT NULL
 AND EXISTS (SELECT 1 FROM stg.stg_raw_x_customorder h
             WHERE upper(trim(h.orderno))=upper(trim(d.orderid)))
 AND upper(trim(d.orderid)) NOT LIKE 'TP%' AND upper(trim(d.orderid)) NOT LIKE 'SP%';
-- Missing headers remain in raw and are excluded from dispatchable demand/routes.
CREATE OR REPLACE VIEW stg.aps_order_detail_orphan AS
 SELECT d.* FROM stg.stg_raw_x_customorderdetail d
 WHERE NOT EXISTS (SELECT 1 FROM stg.stg_raw_x_customorder h
                    WHERE upper(trim(h.orderno))=upper(trim(d.orderid)));

ALTER TABLE public.xinlan_process_route ALTER COLUMN source_version TYPE varchar(100);
ALTER TABLE stg.stg_clean_process_route ALTER COLUMN source_version TYPE varchar(100);
-- Backfill only unambiguous full order + BATCHNO + product matches. Do not guess old identities.
UPDATE public.xinlan_original_order o SET source_detail_key=x.source_detail_key
FROM (SELECT upper(trim(orderid)) order_no, trim(batchno) seq, upper(trim(itemno)) product,
             min(trim(idkey)) source_detail_key FROM stg.aps_order_detail
      GROUP BY 1,2,3 HAVING count(*)=1) x
WHERE o.source_detail_key IS NULL AND upper(trim(o.order_no))=x.order_no
  AND o.seq_no::text=x.seq AND upper(trim(o.order_product_no))=x.product;
UPDATE public.xinlan_sales_order_line l SET source_detail_key=x.source_detail_key
FROM public.xinlan_sales_order h, public.xinlan_product p,
 (SELECT upper(trim(orderid)) order_no,trim(batchno) seq,upper(trim(itemno)) product,
 min(trim(idkey)) source_detail_key FROM stg.aps_order_detail GROUP BY 1,2,3 HAVING count(*)=1) x
WHERE l.source_detail_key IS NULL AND h.id=l.sales_order_id AND h.tenant_id=l.tenant_id
 AND p.id=l.product_id AND p.tenant_id=l.tenant_id AND upper(trim(h.sales_order_no))=x.order_no
 AND l.line_no::text=x.seq AND upper(trim(p.product_code))=x.product;


CREATE INDEX IF NOT EXISTS idx_xinlan_original_source_detail ON public.xinlan_original_order(tenant_id,source_detail_key);
CREATE INDEX IF NOT EXISTS idx_xinlan_sol_source_detail ON public.xinlan_sales_order_line(tenant_id,source_detail_key);
CREATE TABLE IF NOT EXISTS public.xinlan_mes_csv_export (
 tenant_id varchar(32) NOT NULL, batch_no varchar(64) NOT NULL,
 revision integer NOT NULL CHECK(revision>0), fingerprint varchar(64) NOT NULL,
 exported_at timestamptz NOT NULL,
 PRIMARY KEY(tenant_id,batch_no,revision)
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_xinlan_sales_order_line_source_detail
 ON public.xinlan_sales_order_line(tenant_id,source_detail_key);

-- Retire the old (order_no,seq_no) key; Oracle IDKEY owns detail identity.
DO $$
BEGIN
 IF to_regclass('public.ux_xinlan_original_order_bk') IS NOT NULL
    AND pg_get_indexdef(to_regclass('public.ux_xinlan_original_order_bk')) NOT LIKE '%source_detail_key%'
 THEN DROP INDEX public.ux_xinlan_original_order_bk;
 END IF;
END $$;
CREATE UNIQUE INDEX IF NOT EXISTS ux_xinlan_original_order_bk
 ON public.xinlan_original_order(tenant_id,source_detail_key);

COMMIT;
