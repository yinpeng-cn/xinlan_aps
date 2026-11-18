-- 执行一次，然后部署新版 Node-RED 并运行全流程。
-- 仅补充原始快照字段及重置订单主表增量初始化标记，不修改订单或生产排程。
BEGIN;
ALTER TABLE stg.stg_raw_x_customorder ADD COLUMN IF NOT EXISTS popo_type varchar(50);
COMMENT ON COLUMN stg.stg_raw_x_customorder.popo_type IS 'Oracle X_CUSTOMORDER.POPO_TYPE，产品类型（纱卡/牛仔）';
DO $$
BEGIN
    IF to_regclass('stg.etl_watermark') IS NOT NULL THEN
        UPDATE stg.etl_watermark SET initialized=false WHERE source_name='stg_raw_x_customorder';
    END IF;
END $$;
COMMIT;
