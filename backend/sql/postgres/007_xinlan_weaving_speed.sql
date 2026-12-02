-- 人工车速按租户、分厂和轴型维护，不修改 ERP 工艺卡。
CREATE TABLE IF NOT EXISTS public.xinlan_weaving_speed_override (
    tenant_id varchar(64) NOT NULL,
    workshop varchar(255) NOT NULL,
    beam_type varchar(255) NOT NULL,
    speed numeric NOT NULL CHECK (speed > 0 AND speed <> 'Infinity'::numeric AND speed <> 'NaN'::numeric),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, workshop, beam_type),
    CHECK (workshop = trim(workshop) AND workshop <> ''),
    CHECK (beam_type = trim(beam_type) AND beam_type <> '')
);
