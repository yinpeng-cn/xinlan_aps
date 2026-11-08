BEGIN;
-- New/unmaintained imports are transferable. Explicit existing false values remain intact.
ALTER TABLE public.xinlan_beam ALTER COLUMN is_universal SET DEFAULT true;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_schema='stg' AND table_name='stg_clean_beam' AND column_name='is_universal') THEN
        ALTER TABLE stg.stg_clean_beam ALTER COLUMN is_universal SET DEFAULT true;
    END IF;
END $$;
COMMIT;
