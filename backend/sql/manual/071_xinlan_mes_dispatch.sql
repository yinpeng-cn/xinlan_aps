BEGIN;
CREATE TABLE IF NOT EXISTS public.xinlan_mes_csv_dispatch (
 tenant_id varchar(32) NOT NULL, dispatch_no varchar(64) NOT NULL,
 batch_no varchar(64) NOT NULL, revision integer NOT NULL, plan_id bigint NOT NULL,
 status varchar(24) NOT NULL, payload jsonb NOT NULL, warnings jsonb NOT NULL DEFAULT '[]',
 attempt integer NOT NULL DEFAULT 1, created_by bigint, created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(tenant_id,dispatch_no), UNIQUE(tenant_id,batch_no,revision)
);
CREATE TABLE IF NOT EXISTS public.xinlan_mes_preparation_event (
 tenant_id varchar(32) NOT NULL, receipt_no varchar(100) NOT NULL,
 dispatch_no varchar(64) NOT NULL, digest varchar(64) NOT NULL, payload jsonb NOT NULL,
 imported_by bigint, imported_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(tenant_id,receipt_no)
);
CREATE TABLE IF NOT EXISTS public.xinlan_mes_csv_dispatch_attempt (
 tenant_id varchar(32) NOT NULL, dispatch_no varchar(64) NOT NULL, attempt integer NOT NULL,
 row_ids jsonb NOT NULL, exported_by bigint, exported_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(tenant_id,dispatch_no,attempt)
);
CREATE INDEX IF NOT EXISTS idx_xinlan_mes_csv_dispatch_batch ON public.xinlan_mes_csv_dispatch(tenant_id,batch_no,created_at DESC);
COMMIT;
