-- Tenant-owned efficiency overrides for read-only ERP weaving cards.
-- The source staging table is intentionally left untouched.
CREATE TABLE IF NOT EXISTS public.xinlan_weaving_card_efficiency (
    tenant_id VARCHAR(32) NOT NULL,
    source_card_id TEXT NOT NULL,
    efficiency_percent NUMERIC(5, 2) NOT NULL DEFAULT 100,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_xinlan_weaving_card_efficiency
        PRIMARY KEY (tenant_id, source_card_id),
    CONSTRAINT ck_xinlan_weaving_card_efficiency_percent
        CHECK (efficiency_percent BETWEEN 1 AND 120)
);

COMMENT ON TABLE public.xinlan_weaving_card_efficiency IS
    'Tenant-specific efficiency overrides keyed by ERP weaving-card source ID';
