ALTER TABLE public.xinlan_workshop
    ADD COLUMN IF NOT EXISTS efficiency_percent NUMERIC(5, 2) NOT NULL DEFAULT 100
    CHECK (efficiency_percent BETWEEN 1 AND 120);

COMMENT ON COLUMN public.xinlan_workshop.efficiency_percent
    IS '染色及织造排产采用的车间效率百分比，默认 100';
