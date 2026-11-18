-- V3.3.50 demo data cleanup.
-- This script keeps four runnable production orders and the latest confirmed
-- schedule plan. It does not add columns or tables.

BEGIN;

CREATE TEMP TABLE _xinlan_keep_order_no (
    production_order_no varchar(64) PRIMARY KEY
) ON COMMIT DROP;

INSERT INTO _xinlan_keep_order_no (production_order_no)
VALUES
    ('MO-202608-001'),
    ('MO-202608-002'),
    ('MO-202608-003'),
    ('MO-202608-009');

CREATE TEMP TABLE _xinlan_keep_order_id (
    id bigint PRIMARY KEY
) ON COMMIT DROP;

INSERT INTO _xinlan_keep_order_id (id)
SELECT po.id
FROM public.xinlan_production_order po
JOIN _xinlan_keep_order_no keep_no
  ON keep_no.production_order_no = po.production_order_no
WHERE po.tenant_id = '1';

CREATE TEMP TABLE _xinlan_drop_plan_id (
    id bigint PRIMARY KEY
) ON COMMIT DROP;

INSERT INTO _xinlan_drop_plan_id (id)
SELECT id
FROM public.xinlan_schedule_plan
WHERE tenant_id = '1'
  AND id <> 12;

CREATE TEMP TABLE _xinlan_drop_task_id (
    id bigint PRIMARY KEY
) ON COMMIT DROP;

INSERT INTO _xinlan_drop_task_id (id)
SELECT task.id
FROM public.xinlan_schedule_task task
JOIN _xinlan_drop_plan_id drop_plan
  ON drop_plan.id = task.plan_id;

-- Remove children of duplicate trial/confirmed plans before removing the plans.
DELETE FROM public.xinlan_resource_reservation reservation
USING _xinlan_drop_task_id drop_task
WHERE reservation.task_id = drop_task.id;

DELETE FROM public.xinlan_task_precedence precedence
USING _xinlan_drop_task_id drop_task
WHERE precedence.predecessor_task_id = drop_task.id
   OR precedence.successor_task_id = drop_task.id;

DELETE FROM public.xinlan_schedule_change_audit audit
USING _xinlan_drop_plan_id drop_plan
WHERE audit.plan_id = drop_plan.id;

DELETE FROM public.xinlan_schedule_lock_event lock_event
USING _xinlan_drop_plan_id drop_plan
WHERE lock_event.plan_id = drop_plan.id;

DELETE FROM public.xinlan_mes_dispatch dispatch
USING _xinlan_drop_plan_id drop_plan
WHERE dispatch.plan_id = drop_plan.id;

DELETE FROM public.xinlan_schedule_task task
USING _xinlan_drop_plan_id drop_plan
WHERE task.plan_id = drop_plan.id;

DELETE FROM public.xinlan_schedule_plan_metric metric
WHERE metric.tenant_id = '1'
  AND metric.plan_id <> 12;

DELETE FROM public.xinlan_schedule_plan plan
WHERE plan.tenant_id = '1'
  AND plan.id <> 12;

-- Keep snapshots that are still referenced by the retained plan/proposals.
DELETE FROM public.xinlan_schedule_snapshot snapshot
WHERE snapshot.tenant_id = '1'
  AND NOT EXISTS (
      SELECT 1
      FROM public.xinlan_schedule_plan plan
      WHERE plan.tenant_id = snapshot.tenant_id
        AND plan.snapshot_id = snapshot.id
  )
  AND NOT EXISTS (
      SELECT 1
      FROM public.xinlan_split_proposal proposal
      WHERE proposal.tenant_id = snapshot.tenant_id
        AND proposal.snapshot_id = snapshot.id
  )
  AND NOT EXISTS (
      SELECT 1
      FROM public.xinlan_merge_proposal proposal
      WHERE proposal.tenant_id = snapshot.tenant_id
        AND proposal.snapshot_id = snapshot.id
  );

-- Keep the four runnable orders. Other demo orders remain auditable but are
-- excluded from the normal production batch/order workflow.
UPDATE public.xinlan_production_batch batch
SET status = 'CANCELLED',
    updated_time = now(),
    version = GREATEST(COALESCE(batch.version, 0) + 1, 1)
WHERE batch.tenant_id = '1'
  AND batch.production_order_id NOT IN (
      SELECT id FROM _xinlan_keep_order_id
  )
  AND batch.status <> 'CANCELLED';

UPDATE public.xinlan_production_order production_order
SET status = 'CANCELLED',
    updated_time = now(),
    version = GREATEST(COALESCE(production_order.version, 0) + 1, 1)
WHERE production_order.tenant_id = '1'
  AND production_order.id NOT IN (
      SELECT id FROM _xinlan_keep_order_id
  )
  AND production_order.status <> 'CANCELLED';

-- Retain valid split proposals for the four kept orders and reject proposals
-- that point to removed demo orders.
UPDATE public.xinlan_split_proposal proposal
SET status = 'REJECTED',
    confirmed_reason = COALESCE(proposal.confirmed_reason, 'V3.3.50 演示数据清洗：来源生产订单未保留'),
    created_time = proposal.created_time
WHERE proposal.tenant_id = '1'
  AND proposal.production_order_id NOT IN (
      SELECT id FROM _xinlan_keep_order_id
  )
  AND proposal.status <> 'REJECTED';

UPDATE public.xinlan_split_proposal_item item
SET status = 'REJECTED'
WHERE item.tenant_id = '1'
  AND EXISTS (
      SELECT 1
      FROM public.xinlan_split_proposal proposal
      WHERE proposal.tenant_id = item.tenant_id
        AND proposal.id = item.split_proposal_id
        AND proposal.status = 'REJECTED'
  )
  AND item.status <> 'REJECTED';

-- A merge candidate containing a removed order is no longer a valid candidate.
UPDATE public.xinlan_merge_proposal proposal
SET status = 'REJECTED',
    confirmed_reason = COALESCE(proposal.confirmed_reason, 'V3.3.50 演示数据清洗：候选成员订单未保留')
WHERE proposal.tenant_id = '1'
  AND proposal.status = 'PROPOSED'
  AND EXISTS (
      SELECT 1
      FROM public.xinlan_merge_proposal_item item
      JOIN public.xinlan_production_order production_order
        ON production_order.tenant_id = item.tenant_id
       AND production_order.id = item.production_order_id
      WHERE item.tenant_id = proposal.tenant_id
        AND item.merge_proposal_id = proposal.id
        AND production_order.id NOT IN (
            SELECT id FROM _xinlan_keep_order_id
        )
  );

-- Sales orders without one of the four retained production orders are kept as
-- history but removed from the default active workflow.
UPDATE public.xinlan_sales_order sales_order
SET status = 'CANCELLED',
    updated_time = now(),
    version = GREATEST(COALESCE(sales_order.version, 0) + 1, 1)
WHERE sales_order.tenant_id = '1'
  AND NOT EXISTS (
      SELECT 1
      FROM public.xinlan_sales_order_line line
      JOIN public.xinlan_production_order production_order
        ON production_order.tenant_id = line.tenant_id
       AND production_order.sales_order_line_id = line.id
      JOIN _xinlan_keep_order_id keep_order
        ON keep_order.id = production_order.id
      WHERE line.tenant_id = sales_order.tenant_id
        AND line.sales_order_id = sales_order.id
  );

UPDATE public.xinlan_sales_order sales_order
SET status = 'CONFIRMED',
    updated_time = now(),
    version = GREATEST(COALESCE(sales_order.version, 0) + 1, 1)
WHERE sales_order.tenant_id = '1'
  AND EXISTS (
      SELECT 1
      FROM public.xinlan_sales_order_line line
      JOIN public.xinlan_production_order production_order
        ON production_order.tenant_id = line.tenant_id
       AND production_order.sales_order_line_id = line.id
      JOIN _xinlan_keep_order_id keep_order
        ON keep_order.id = production_order.id
      WHERE line.tenant_id = sales_order.tenant_id
        AND line.sales_order_id = sales_order.id
  )
  AND sales_order.status <> 'CONFIRMED';

UPDATE public.xinlan_sales_order_line line
SET status = 'CANCELLED',
    updated_time = now(),
    version = GREATEST(COALESCE(line.version, 0) + 1, 1)
WHERE line.tenant_id = '1'
  AND EXISTS (
      SELECT 1
      FROM public.xinlan_sales_order sales_order
      WHERE sales_order.tenant_id = line.tenant_id
        AND sales_order.id = line.sales_order_id
        AND sales_order.status = 'CANCELLED'
  )
  AND line.status <> 'CANCELLED';

COMMIT;
