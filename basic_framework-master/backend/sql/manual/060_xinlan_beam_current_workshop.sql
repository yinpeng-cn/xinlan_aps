BEGIN;
SET LOCAL lock_timeout='3s';
ALTER TABLE public.xinlan_beam ADD COLUMN IF NOT EXISTS current_workshop_id bigint;
-- Backfill only when an actual machine association provides the location.
UPDATE public.xinlan_beam b SET current_workshop_id=m.workshop_id
FROM public.xinlan_machine m
WHERE b.current_workshop_id IS NULL AND b.current_machine_id=m.id
  AND b.tenant_id=m.tenant_id AND m.workshop_id IS NOT NULL;
CREATE SCHEMA IF NOT EXISTS stg;
CREATE UNLOGGED TABLE IF NOT EXISTS stg.stg_raw_x_loom_machine (
    machine_code varchar(64) PRIMARY KEY,
    machine_model varchar(64), workshop_name varchar(128),
    src_factory text, etl_batch_id integer,
    etl_ts timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);
COMMIT;
