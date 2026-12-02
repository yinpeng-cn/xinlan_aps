-- 人工车速按租户、染色类型和机台维护。
CREATE TABLE IF NOT EXISTS public.xinlan_dye_speed_override (
    tenant_id varchar(32) NOT NULL,
    dye_type varchar(16) NOT NULL CHECK (dye_type IN ('片染', '束染')),
    machine_code varchar(128) NOT NULL CHECK (machine_code = upper(trim(machine_code)) AND machine_code <> ''),
    speed numeric(12, 3) NOT NULL CHECK (speed > 0 AND speed <> 'NaN'::numeric),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, dye_type, machine_code)
);
