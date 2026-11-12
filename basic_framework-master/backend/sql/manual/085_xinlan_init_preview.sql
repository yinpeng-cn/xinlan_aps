-- ============================================================================
-- 085 · 084 初始化前预演（只读，不写库）
-- 跑法：
--   psql -h 127.0.0.1 -p 5432 -U xinlan -d xinlan_auxiliary_schedule \
--        -v ON_ERROR_STOP=1 -f basic_framework-master/backend/sql/manual/085_xinlan_init_preview.sql
-- ============================================================================
SELECT count(*) AS 迁移中锁 FROM pg_locks WHERE locktype = 'advisory';

DO $$
DECLARE t text; n bigint;
BEGIN
    FOREACH t IN ARRAY ARRAY['xinlan_sales_order','xinlan_sales_order_line','xinlan_original_order',
                              'xinlan_process_route','xinlan_process_operation','xinlan_process_operation_precedence',
                              'xinlan_production_order','xinlan_production_batch','xinlan_production_order_process_binding',
                              'xinlan_schedule_plan','xinlan_schedule_task','xinlan_schedule_task_segment',
                              'xinlan_schedule_task_batch','xinlan_task_precedence','xinlan_schedule_plan_metric',
                              'xinlan_schedule_change_audit','xinlan_schedule_lock_event','xinlan_schedule_snapshot',
                              'xinlan_schedule_unlock_request','xinlan_resource_reservation','xinlan_material_allocation',
                              'xinlan_execution_feedback','xinlan_production_report','xinlan_merge_proposal',
                              'xinlan_merge_proposal_item','xinlan_split_proposal','xinlan_split_proposal_item',
                              'xinlan_yarn_reservation','xinlan_beam_lifecycle_event','xinlan_mes_dispatch',
                              'xinlan_mes_csv_export','xinlan_mes_csv_dispatch','xinlan_mes_csv_dispatch_attempt',
                              'xinlan_mes_preparation_event','xinlan_recommendation_evidence']
    LOOP
        IF to_regclass('public.' || t) IS NULL THEN
            RAISE NOTICE '% : 表不存在，084 会跳过', t;
        ELSE
            EXECUTE format('SELECT count(*) FROM public.%I', t) INTO n;
            RAISE NOTICE '% : %', t, n;
        END IF;
    END LOOP;
END $$;

DO $$
DECLARE r record; n bigint; total bigint := 0;
BEGIN
    FOR r IN SELECT c.relname FROM pg_class c JOIN pg_namespace ns ON ns.oid = c.relnamespace
              WHERE ns.nspname = 'stg' AND c.relkind = 'r' AND c.relname LIKE 'stg\_raw\_%'
    LOOP
        EXECUTE format('SELECT count(*) FROM stg.%I', r.relname) INTO n;
        total := total + n;
    END LOOP;
    RAISE NOTICE 'stg_raw_* 合计行数 : %', total;
END $$;

SELECT count(*) AS 水位行数 FROM stg.etl_watermark;

SELECT min(in_time) AS 入库最早, max(in_time) AS 入库最晚,
       count(*) FILTER (WHERE in_time < (CURRENT_DATE - INTERVAL '12 months')) AS 窗口外入库行
  FROM stg.stg_raw_srm_wms_yarnin;

SELECT min(out_time) AS 出库最早, max(out_time) AS 出库最晚,
       count(*) FILTER (WHERE out_time < (CURRENT_DATE - INTERVAL '12 months')) AS 窗口外出库行
  FROM stg.stg_raw_srm_wms_yarnout;

SELECT count(*) AS 当前可排产明细,
       count(*) FILTER (WHERE trim(status) IN ('已排产','生产中','已关闭','关闭','生产完成')) AS 其中重新迁移后会被闸门挡掉
  FROM stg.aps_order_detail_scope WHERE exclude_reason IS NULL;

SELECT count(*) AS 织轴总数,
       count(*) FILTER (WHERE current_machine_id IS NOT NULL OR occupancy_cycle_id IS NOT NULL) AS 带占用状态的轴
  FROM public.xinlan_beam;
