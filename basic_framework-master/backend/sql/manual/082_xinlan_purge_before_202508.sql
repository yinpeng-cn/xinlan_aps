-- ============================================================================
-- 082 · 订单域历史数据清理（写库；整体一个事务，任一条报错即整批回滚）
-- 前置：先跑 081 看量级；确认 Node-RED 没在跑全流程（迁移持会话级 advisory lock 时本事务会排队）。
-- 口径（2026-11-11）：业务数据保留 2025-08-01 之后；织造资源只清历史表（2023-01-01 之前）。
-- 不动：纱线库存/在途/采购（库存=入−出 要全量，且 snapshot_at 记的是抽取时间）、
--       物料/产品/客户/机台/车间等主数据、织轴与钢筘「台账」（老轴可能仍在库）、sys_*、apscheduler_jobs。
-- 幂等：081 全为 0 时再跑本文件不产生任何删除。
-- 跑法：
--   psql -h 127.0.0.1 -p 5432 -U xinlan -d xinlan_auxiliary_schedule \
--        -v ON_ERROR_STOP=1 -f basic_framework-master/backend/sql/manual/082_xinlan_purge_before_202508.sql
-- ============================================================================
BEGIN;
SET LOCAL statement_timeout = '600s';

CREATE TEMP TABLE _p_so ON COMMIT DROP AS
SELECT id, sales_order_no FROM public.xinlan_sales_order WHERE order_date < DATE '2025-08-01';

CREATE TEMP TABLE _p_sol ON COMMIT DROP AS
SELECT id FROM public.xinlan_sales_order_line
WHERE sales_order_id IN (SELECT id FROM _p_so)
   OR sales_order_id NOT IN (SELECT id FROM public.xinlan_sales_order);

CREATE TEMP TABLE _p_po ON COMMIT DROP AS
SELECT id, production_order_no FROM public.xinlan_production_order
WHERE sales_order_line_id IN (SELECT id FROM _p_sol)
   OR sales_order_line_id NOT IN (SELECT id FROM public.xinlan_sales_order_line);

CREATE TEMP TABLE _p_batch ON COMMIT DROP AS
SELECT id FROM public.xinlan_production_batch
WHERE production_order_id IN (SELECT id FROM _p_po)
   OR production_order_id NOT IN (SELECT id FROM public.xinlan_production_order);

CREATE TEMP TABLE _p_task ON COMMIT DROP AS
SELECT id FROM public.xinlan_schedule_task
WHERE batch_id IN (SELECT id FROM _p_batch)
   OR batch_id NOT IN (SELECT id FROM public.xinlan_production_batch);

CREATE TEMP TABLE _p_plan ON COMMIT DROP AS
SELECT p.id FROM public.xinlan_schedule_plan p
WHERE p.generated_at < DATE '2025-08-01'
  AND NOT EXISTS (SELECT 1 FROM public.xinlan_schedule_task t WHERE t.plan_id = p.id AND t.id NOT IN (SELECT id FROM _p_task));

CREATE TEMP TABLE _p_route ON COMMIT DROP AS
SELECT r.id FROM public.xinlan_process_route r
WHERE NOT EXISTS (SELECT 1 FROM public.xinlan_production_batch b WHERE b.route_id = r.id AND b.id NOT IN (SELECT id FROM _p_batch))
  AND NOT EXISTS (SELECT 1 FROM public.xinlan_production_order_process_binding pb WHERE pb.route_id = r.id)
  AND NOT EXISTS (SELECT 1 FROM public.xinlan_sales_order so WHERE so.id NOT IN (SELECT id FROM _p_so) AND r.route_code LIKE so.sales_order_no || '-%');

CREATE TEMP TABLE _p_split ON COMMIT DROP AS
SELECT id FROM public.xinlan_split_proposal
WHERE production_order_id IN (SELECT id FROM _p_po)
   OR production_order_id NOT IN (SELECT id FROM public.xinlan_production_order);

DELETE FROM public.xinlan_resource_reservation WHERE task_id IN (SELECT id FROM _p_task);
DELETE FROM public.xinlan_material_allocation WHERE batch_id IN (SELECT id FROM _p_batch) OR task_id IN (SELECT id FROM _p_task);
DELETE FROM public.xinlan_task_precedence WHERE predecessor_task_id IN (SELECT id FROM _p_task) OR successor_task_id IN (SELECT id FROM _p_task);
DELETE FROM public.xinlan_schedule_task_segment WHERE task_id IN (SELECT id FROM _p_task);
DELETE FROM public.xinlan_schedule_task_batch WHERE task_id IN (SELECT id FROM _p_task) OR batch_id IN (SELECT id FROM _p_batch);
DELETE FROM public.xinlan_execution_feedback WHERE task_id IN (SELECT id FROM _p_task);
DELETE FROM public.xinlan_production_report WHERE batch_id IN (SELECT id FROM _p_batch) OR task_id IN (SELECT id FROM _p_task);
DELETE FROM public.xinlan_schedule_change_audit WHERE plan_id IN (SELECT id FROM _p_plan) OR task_id IN (SELECT id FROM _p_task);
DELETE FROM public.xinlan_schedule_lock_event WHERE batch_id IN (SELECT id FROM _p_batch) OR plan_id IN (SELECT id FROM _p_plan);
DELETE FROM public.xinlan_mes_dispatch WHERE plan_id IN (SELECT id FROM _p_plan);
DELETE FROM public.xinlan_schedule_plan_metric WHERE plan_id IN (SELECT id FROM _p_plan);
DELETE FROM public.xinlan_schedule_task WHERE id IN (SELECT id FROM _p_task);
DELETE FROM public.xinlan_schedule_plan WHERE id IN (SELECT id FROM _p_plan);
DELETE FROM public.xinlan_schedule_snapshot s
WHERE s.snapshot_at < DATE '2025-08-01'
  AND NOT EXISTS (SELECT 1 FROM public.xinlan_schedule_plan p WHERE p.snapshot_id = s.id)
  AND NOT EXISTS (SELECT 1 FROM public.xinlan_merge_proposal m WHERE m.snapshot_id = s.id)
  AND NOT EXISTS (SELECT 1 FROM public.xinlan_split_proposal sp WHERE sp.snapshot_id = s.id);
DELETE FROM public.xinlan_split_proposal_item WHERE split_proposal_id IN (SELECT id FROM _p_split);
DELETE FROM public.xinlan_split_proposal WHERE id IN (SELECT id FROM _p_split);
DELETE FROM public.xinlan_production_batch WHERE id IN (SELECT id FROM _p_batch);
DELETE FROM public.xinlan_production_order_process_binding WHERE production_order_id IN (SELECT id FROM _p_po);
DELETE FROM public.xinlan_production_order WHERE id IN (SELECT id FROM _p_po);
DELETE FROM public.xinlan_sales_order_line WHERE id IN (SELECT id FROM _p_sol);
DELETE FROM public.xinlan_sales_order WHERE id IN (SELECT id FROM _p_so);
DELETE FROM public.xinlan_process_operation_precedence WHERE route_id IN (SELECT id FROM _p_route);
DELETE FROM public.xinlan_process_operation WHERE route_id IN (SELECT id FROM _p_route);
DELETE FROM public.xinlan_process_route WHERE id IN (SELECT id FROM _p_route);
DELETE FROM public.xinlan_yarn_reservation y
WHERE NOT EXISTS (SELECT 1 FROM public.xinlan_sales_order so WHERE so.sales_order_no = y.production_order_no)
  AND NOT EXISTS (SELECT 1 FROM public.xinlan_production_order po WHERE po.production_order_no = y.production_order_no);
DELETE FROM public.xinlan_original_order o
WHERE NOT EXISTS (SELECT 1 FROM public.xinlan_sales_order so WHERE so.sales_order_no = o.order_no)
  AND NOT EXISTS (SELECT 1 FROM stg.stg_clean_original_order c WHERE c.order_no = o.order_no);
DELETE FROM public.xinlan_beam_usage_history WHERE production_date < TIMESTAMP '2023-01-01 00:00:00';
DELETE FROM public.xinlan_equipment_fault WHERE fault_at < TIMESTAMP '2023-01-01 00:00:00';

COMMIT;
