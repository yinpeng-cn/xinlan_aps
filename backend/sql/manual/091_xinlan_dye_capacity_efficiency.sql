-- Tenant-scoped efficiency overrides keyed by dye type, ERP product code, and machine.
-- ERP staging tables remain read-only and unchanged.
CREATE TABLE IF NOT EXISTS public.xinlan_dye_capacity_efficiency (
    tenant_id VARCHAR(32) NOT NULL,
    dye_type VARCHAR(16) NOT NULL,
    product_code VARCHAR(128) NOT NULL,
    machine_code VARCHAR(128) NOT NULL,
    efficiency_percent NUMERIC(5, 2) NOT NULL DEFAULT 100,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_xinlan_dye_capacity_efficiency
        PRIMARY KEY (tenant_id, dye_type, product_code, machine_code),
    CONSTRAINT ck_xinlan_dye_capacity_efficiency_type
        CHECK (dye_type IN ('片染', '束染')),
    CONSTRAINT ck_xinlan_dye_capacity_efficiency_percent
        CHECK (efficiency_percent BETWEEN 1 AND 120)
);

COMMENT ON TABLE public.xinlan_dye_capacity_efficiency IS
    'Tenant-specific dye efficiency keyed by dye type, ERP product item, and dyeing machine';
