-- 084 · 迁移域初始化（清 public 迁移/排产数据 + 清订单/工艺/计划镜像 + 重置抽取水位）
-- 前置：pg_dump 备份已验真；Node-RED 没有在跑（脚本持迁移同名 advisory lock，抢不到即报错退出）。
-- 跑法：先跑 085 预演看行数，再执行
--   psql -h 127.0.0.1 -p 5432 -U xinlan -d xinlan_auxiliary_schedule -v ON_ERROR_STOP=1 \
--        -v confirm=YES -f basic_framework-master/backend/sql/manual/084_xinlan_init_migrated_domain.sql
-- 不动：sys_*、客户/产品/物料/工序/车间/机台、资源日历、产品设备映射（含单批上限）、
--       纱线库存/在途/结存/采购、织轴与钢筘台账本身、编码映射、MES 序号台账。
--       stg 里纱线出入库/采购/用量/纱线档案这 8 张原始表也不清：库存=入−出，
--       清掉后重抽只有 12 个月，结存会算错；其余 stg_raw_* 全清，旧单不会回来。
-- 执行后：下一轮全流程按 12 个月窗口重新抽取并清洗，预计耗时较长。

\if :{?confirm}
\else
\echo 'ABORT: 需要 -v confirm=YES'
\quit
\endif

BEGIN;
SET LOCAL statement_timeout = 0;
SET LOCAL lock_timeout = '30s';

DO $$
BEGIN
    IF NOT pg_try_advisory_lock(hashtext('xinlan_aps_migration_99')) THEN
        RAISE EXCEPTION '迁移流程正在运行（advisory lock 被占用），本次退出';
    END IF;
END $$;

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['xinlan_mes_preparation_event','xinlan_mes_csv_dispatch_attempt',
                              'xinlan_mes_csv_dispatch','xinlan_mes_csv_export','xinlan_mes_dispatch',
                              'xinlan_schedule_unlock_request']
    LOOP
        IF to_regclass('public.' || t) IS NOT NULL THEN
            EXECUTE 'DELETE FROM public.' || t;
        END IF;
    END LOOP;
END $$;

DELETE FROM public.xinlan_schedule_change_audit;
DELETE FROM public.xinlan_schedule_lock_event;
DELETE FROM public.xinlan_schedule_plan_metric;
DELETE FROM public.xinlan_schedule_task_segment;
DELETE FROM public.xinlan_schedule_task_batch;
DELETE FROM public.xinlan_task_precedence;
DELETE FROM public.xinlan_recommendation_evidence;
DELETE FROM public.xinlan_execution_feedback;
DELETE FROM public.xinlan_production_report;
DELETE FROM public.xinlan_material_allocation;
DELETE FROM public.xinlan_resource_reservation;
DELETE FROM public.xinlan_schedule_task;
DELETE FROM public.xinlan_schedule_plan;
DELETE FROM public.xinlan_schedule_snapshot;
DELETE FROM public.xinlan_split_proposal_item;
DELETE FROM public.xinlan_split_proposal;
DELETE FROM public.xinlan_merge_proposal_item;
DELETE FROM public.xinlan_merge_proposal;
DELETE FROM public.xinlan_production_batch;
DELETE FROM public.xinlan_production_order_process_binding;
DELETE FROM public.xinlan_production_order;
DELETE FROM public.xinlan_sales_order_line;
DELETE FROM public.xinlan_sales_order;
DELETE FROM public.xinlan_original_order;
DELETE FROM public.xinlan_process_operation_precedence
 WHERE route_id IN (SELECT id FROM public.xinlan_process_route WHERE source_system = 'ERP');
DELETE FROM public.xinlan_process_operation
 WHERE route_id IN (SELECT id FROM public.xinlan_process_route WHERE source_system = 'ERP');
DELETE FROM public.xinlan_process_route WHERE source_system = 'ERP';
DELETE FROM public.xinlan_yarn_reservation;
DELETE FROM public.xinlan_beam_lifecycle_event;

UPDATE public.xinlan_beam SET
       current_machine_id = NULL,
       current_batch_id = NULL,
       expected_off_machine_at = NULL,
       actual_off_machine_at = NULL,
       expected_return_at = NULL,
       actual_return_at = NULL,
       occupancy_cycle_id = NULL,
       cycle_started_at = NULL,
       actual_event_cycle_id = NULL,
       occupancy_is_outsourced = FALSE,
       last_actual_event_at = NULL,
       last_lifecycle_event_at = NULL,
       updated_time = CURRENT_TIMESTAMP
 WHERE current_machine_id IS NOT NULL
    OR current_batch_id IS NOT NULL
    OR occupancy_cycle_id IS NOT NULL
    OR actual_event_cycle_id IS NOT NULL;

UPDATE public.xinlan_beam SET status = 'AVAILABLE', updated_time = CURRENT_TIMESTAMP
 WHERE status IN ('FULL', 'MOUNTING', 'OCCUPIED', 'DYEING', 'TURNAROUND');

UPDATE public.xinlan_comb SET status = 'AVAILABLE', updated_time = CURRENT_TIMESTAMP
 WHERE status = 'MOUNTING';

DO $$
DECLARE r RECORD;
BEGIN
    FOR r IN SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
              WHERE n.nspname = 'stg' AND c.relkind = 'r' AND c.relname LIKE 'stg\_raw\_%'
                AND c.relname NOT IN ('stg_raw_srm_wms_yarnin', 'stg_raw_srm_wms_yarnindtl',
                                      'stg_raw_srm_wms_yarnout', 'stg_raw_srm_wms_yarnoutdtl',
                                      'stg_raw_srm_buy_yarnreq', 'stg_raw_srm_buy_yarnreqdtl',
                                      'stg_raw_srm_prod_yarnuse', 'stg_raw_d_yarnprofile')
    LOOP
        EXECUTE format('TRUNCATE TABLE stg.%I', r.relname);
    END LOOP;
    FOR r IN SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
              WHERE n.nspname = 'stg' AND c.relkind = 'r' AND c.relname LIKE 'stg\_clean\_%'
    LOOP
        EXECUTE format('TRUNCATE TABLE stg.%I', r.relname);
    END LOOP;
END $$;

DELETE FROM stg.etl_watermark;

COMMIT;

SELECT pg_advisory_unlock(hashtext('xinlan_aps_migration_99')) AS 已释放防重入锁;

SELECT 'public.xinlan_sales_order' AS 表, count(*) AS 行数 FROM public.xinlan_sales_order
UNION ALL SELECT 'public.xinlan_sales_order_line', count(*) FROM public.xinlan_sales_order_line
UNION ALL SELECT 'public.xinlan_original_order', count(*) FROM public.xinlan_original_order
UNION ALL SELECT 'public.xinlan_process_route', count(*) FROM public.xinlan_process_route
UNION ALL SELECT 'public.xinlan_production_order', count(*) FROM public.xinlan_production_order
UNION ALL SELECT 'public.xinlan_production_batch', count(*) FROM public.xinlan_production_batch
UNION ALL SELECT 'public.xinlan_schedule_task', count(*) FROM public.xinlan_schedule_task
UNION ALL SELECT 'public.xinlan_schedule_plan', count(*) FROM public.xinlan_schedule_plan
UNION ALL SELECT 'public.xinlan_beam', count(*) FROM public.xinlan_beam
UNION ALL SELECT 'public.xinlan_comb', count(*) FROM public.xinlan_comb
UNION ALL SELECT 'public.xinlan_customer', count(*) FROM public.xinlan_customer
UNION ALL SELECT 'public.xinlan_product', count(*) FROM public.xinlan_product
UNION ALL SELECT 'public.xinlan_machine', count(*) FROM public.xinlan_machine
UNION ALL SELECT 'public.xinlan_resource_calendar', count(*) FROM public.xinlan_resource_calendar
UNION ALL SELECT 'stg.etl_watermark', count(*) FROM stg.etl_watermark;
