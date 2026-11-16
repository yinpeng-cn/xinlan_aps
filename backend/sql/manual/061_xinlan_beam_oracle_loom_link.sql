-- Dedicated full snapshot: business extraction date windows must not hide beam links.
CREATE UNLOGGED TABLE IF NOT EXISTS stg.stg_raw_x_beam_loom_link (
    beam_code varchar(64) PRIMARY KEY,
    machine_code varchar(64),
    src_factory text,
    etl_batch_id integer,
    etl_ts timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);
