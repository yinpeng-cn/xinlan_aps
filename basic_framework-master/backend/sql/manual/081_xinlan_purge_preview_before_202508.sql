-- ============================================================================
-- 081 · 订单域历史数据预演（只读，不写库）
-- 口径（2026-11-11 用户拍板）：业务数据保留 2025-08-01 之后；织造资源保留 2023-01-01 之后。
-- 输出：每张表将被删除的行数。跑法：
--   psql -h 127.0.0.1 -p 5432 -U xinlan -d xinlan_auxiliary_schedule \
--        -v ON_ERROR_STOP=1 -f basic_framework-master/backend/sql/manual/081_xinlan_purge_preview_before_202508.sql
-- 幂等：纯 SELECT。执行 082 之后再跑本文件，除路线外应全为 0。
-- ============================================================================
WITH p_so AS (
  SELECT id, sales_order_no FROM public.xinlan_sales_order WHERE order_date < DATE '2025-08-01'
), p_sol AS (
  SELECT id FROM public.xinlan_sales_order_line
  WHERE sales_order_id IN (SELECT id FROM p_so)
     OR sales_order_id NOT IN (SELECT id FROM public.xinlan_sales_order)
), p_po AS (
  SELECT id, production_order_no FROM public.xinlan_production_order
  WHERE sales_order_line_id IN (SELECT id FROM p_sol)
     OR sales_order_line_id NOT IN (SELECT id FROM public.xinlan_sales_order_line)
), p_batch AS (
  SELECT id FROM public.xinlan_production_batch
  WHERE production_order_id IN (SELECT id FROM p_po)
     OR production_order_id NOT IN (SELECT id FROM public.xinlan_production_order)
), p_task AS (
  SELECT id FROM public.xinlan_schedule_task
  WHERE batch_id IN (SELECT id FROM p_batch)
     OR batch_id NOT IN (SELECT id FROM public.xinlan_production_batch)
), p_plan AS (
  SELECT p.id FROM public.xinlan_schedule_plan p
  WHERE p.generated_at < DATE '2025-08-01'
    AND NOT EXISTS (SELECT 1 FROM public.xinlan_schedule_task t WHERE t.plan_id = p.id AND t.id NOT IN (SELECT id FROM p_task))
), p_route AS (
  SELECT r.id FROM public.xinlan_process_route r
  WHERE NOT EXISTS (SELECT 1 FROM public.xinlan_production_batch b WHERE b.route_id = r.id AND b.id NOT IN (SELECT id FROM p_batch))
    AND NOT EXISTS (SELECT 1 FROM public.xinlan_production_order_process_binding pb WHERE pb.route_id = r.id)
    AND NOT EXISTS (SELECT 1 FROM public.xinlan_sales_order so WHERE so.id NOT IN (SELECT id FROM p_so) AND r.route_code LIKE so.sales_order_no || '-%')
), p_split AS (
  SELECT id FROM public.xinlan_split_proposal
  WHERE production_order_id IN (SELECT id FROM p_po)
     OR production_order_id NOT IN (SELECT id FROM public.xinlan_production_order)
), p_snap AS (
  SELECT s.id FROM public.xinlan_schedule_snapshot s
  WHERE s.snapshot_at < DATE '2025-08-01'
    AND NOT EXISTS (SELECT 1 FROM public.xinlan_schedule_plan p WHERE p.snapshot_id = s.id AND p.id NOT IN (SELECT id FROM p_plan))
    AND NOT EXISTS (SELECT 1 FROM public.xinlan_merge_proposal m WHERE m.snapshot_id = s.id)
    AND NOT EXISTS (SELECT 1 FROM public.xinlan_split_proposal sp WHERE sp.snapshot_id = s.id)
), p_orig AS (
  SELECT o.id FROM public.xinlan_original_order o
  WHERE NOT EXISTS (SELECT 1 FROM public.xinlan_sales_order so WHERE so.id NOT IN (SELECT id FROM p_so) AND so.sales_order_no = o.order_no)
    AND NOT EXISTS (SELECT 1 FROM stg.stg_clean_original_order c WHERE c.order_no = o.order_no)
)
SELECT 'xinlan_sales_order' AS tbl, count(*) AS rows_to_purge FROM p_so
UNION ALL SELECT 'xinlan_sales_order_line', count(*) FROM p_sol
UNION ALL SELECT 'xinlan_production_order', count(*) FROM p_po
UNION ALL SELECT 'xinlan_production_batch', count(*) FROM p_batch
UNION ALL SELECT 'xinlan_schedule_task', count(*) FROM p_task
UNION ALL SELECT 'xinlan_schedule_plan', count(*) FROM p_plan
UNION ALL SELECT 'xinlan_process_route', count(*) FROM p_route
UNION ALL SELECT 'xinlan_process_operation', count(*) FROM public.xinlan_process_operation WHERE route_id IN (SELECT id FROM p_route)
UNION ALL SELECT 'xinlan_process_operation_precedence', count(*) FROM public.xinlan_process_operation_precedence WHERE route_id IN (SELECT id FROM p_route)
UNION ALL SELECT 'xinlan_resource_reservation', count(*) FROM public.xinlan_resource_reservation WHERE task_id IN (SELECT id FROM p_task)
UNION ALL SELECT 'xinlan_material_allocation', count(*) FROM public.xinlan_material_allocation WHERE batch_id IN (SELECT id FROM p_batch) OR task_id IN (SELECT id FROM p_task)
UNION ALL SELECT 'xinlan_task_precedence', count(*) FROM public.xinlan_task_precedence WHERE predecessor_task_id IN (SELECT id FROM p_task) OR successor_task_id IN (SELECT id FROM p_task)
UNION ALL SELECT 'xinlan_schedule_task_segment', count(*) FROM public.xinlan_schedule_task_segment WHERE task_id IN (SELECT id FROM p_task)
UNION ALL SELECT 'xinlan_schedule_task_batch', count(*) FROM public.xinlan_schedule_task_batch WHERE task_id IN (SELECT id FROM p_task) OR batch_id IN (SELECT id FROM p_batch)
UNION ALL SELECT 'xinlan_production_report', count(*) FROM public.xinlan_production_report WHERE batch_id IN (SELECT id FROM p_batch) OR task_id IN (SELECT id FROM p_task)
UNION ALL SELECT 'xinlan_execution_feedback', count(*) FROM public.xinlan_execution_feedback WHERE task_id IN (SELECT id FROM p_task)
UNION ALL SELECT 'xinlan_schedule_change_audit', count(*) FROM public.xinlan_schedule_change_audit WHERE plan_id IN (SELECT id FROM p_plan) OR task_id IN (SELECT id FROM p_task)
UNION ALL SELECT 'xinlan_schedule_lock_event', count(*) FROM public.xinlan_schedule_lock_event WHERE batch_id IN (SELECT id FROM p_batch) OR plan_id IN (SELECT id FROM p_plan)
UNION ALL SELECT 'xinlan_mes_dispatch', count(*) FROM public.xinlan_mes_dispatch WHERE plan_id IN (SELECT id FROM p_plan)
UNION ALL SELECT 'xinlan_schedule_plan_metric', count(*) FROM public.xinlan_schedule_plan_metric WHERE plan_id IN (SELECT id FROM p_plan)
UNION ALL SELECT 'xinlan_schedule_snapshot', count(*) FROM p_snap
UNION ALL SELECT 'xinlan_split_proposal_item', count(*) FROM public.xinlan_split_proposal_item WHERE split_proposal_id IN (SELECT id FROM p_split)
UNION ALL SELECT 'xinlan_split_proposal', count(*) FROM p_split
UNION ALL SELECT 'xinlan_production_order_process_binding', count(*) FROM public.xinlan_production_order_process_binding WHERE production_order_id IN (SELECT id FROM p_po)
UNION ALL SELECT 'xinlan_yarn_reservation', count(*) FROM public.xinlan_yarn_reservation y
  WHERE NOT EXISTS (SELECT 1 FROM public.xinlan_sales_order so WHERE so.id NOT IN (SELECT id FROM p_so) AND so.sales_order_no = y.production_order_no)
    AND NOT EXISTS (SELECT 1 FROM public.xinlan_production_order po WHERE po.id NOT IN (SELECT id FROM p_po) AND po.production_order_no = y.production_order_no)
UNION ALL SELECT 'xinlan_original_order', count(*) FROM p_orig
UNION ALL SELECT 'xinlan_beam_usage_history', count(*) FROM public.xinlan_beam_usage_history WHERE production_date < TIMESTAMP '2023-01-01 00:00:00'
UNION ALL SELECT 'xinlan_equipment_fault', count(*) FROM public.xinlan_equipment_fault WHERE fault_at < TIMESTAMP '2023-01-01 00:00:00';

SELECT date_part('year', order_date)::int AS yr, count(*) AS orders
FROM public.xinlan_sales_order
GROUP BY 1
ORDER BY 1;
