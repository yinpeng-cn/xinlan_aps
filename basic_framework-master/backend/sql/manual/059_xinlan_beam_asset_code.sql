-- APS-maintained asset identifier. Existing ERP identifiers retain their meaning.
BEGIN;
SET LOCAL lock_timeout='3s';
ALTER TABLE public.xinlan_beam ADD COLUMN IF NOT EXISTS asset_code varchar(64);
COMMIT;
