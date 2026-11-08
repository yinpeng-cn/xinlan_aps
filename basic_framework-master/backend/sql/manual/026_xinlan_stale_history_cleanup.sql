-- V3.3.50 stale proposal/trial-plan cleanup.
--
-- This migration removes operational residue created by repeated demo/test
-- confirmations without deleting the audit trail:
--   1. invalid split proposals are rejected;
--   2. their items are rejected as well;
--   3. orphan TRIAL plans are cancelled and their executable children removed;
--   4. BATCH_SCHEME_* audit rows are retained for traceability.
--
-- A split proposal is current only when the order still has MATERIAL_WAIT
-- batches and the proposal total exactly equals their current quantity. A
-- READY/SCHEDULED/COMPLETED order must not resurrect an old proposal.

BEGIN;

CREATE TEMP TABLE _xinlan_stale_split_proposal (
    tenant_id VARCHAR(32) NOT NULL,
    proposal_id BIGINT NOT NULL,
    PRIMARY KEY (tenant_id, proposal_id)
) ON COMMIT DROP;

INSERT INTO _xinlan_stale_split_proposal (tenant_id, proposal_id)
SELECT proposal.tenant_id, proposal.id
FROM public.xinlan_split_proposal proposal
JOIN public.xinlan_production_order production_order
  ON production_order.tenant_id = proposal.tenant_id
 AND production_order.id = proposal.production_order_id
LEFT JOIN public.xinlan_production_batch pending_batch
  ON pending_batch.tenant_id = proposal.tenant_id
 AND pending_batch.production_order_id = proposal.production_order_id
 AND pending_batch.status = 'MATERIAL_WAIT'
 AND pending_batch.quantity > 0
WHERE proposal.status IN ('PROPOSED', 'DRAFT')
GROUP BY proposal.tenant_id, proposal.id, proposal.total_quantity
HAVING COUNT(pending_batch.id) = 0
    OR proposal.total_quantity <> COALESCE(SUM(pending_batch.quantity), 0);

UPDATE public.xinlan_split_proposal_item item
SET status = 'REJECTED'
FROM _xinlan_stale_split_proposal stale
WHERE item.tenant_id = stale.tenant_id
  AND item.split_proposal_id = stale.proposal_id
  AND item.status <> 'REJECTED';

UPDATE public.xinlan_split_proposal proposal
SET status = 'REJECTED',
    confirmed_reason = COALESCE(
        proposal.confirmed_reason,
        'V3.3.50 数据清理：拆分建议已不匹配当前待备料数量'
    )
FROM _xinlan_stale_split_proposal stale
WHERE proposal.tenant_id = stale.tenant_id
  AND proposal.id = stale.proposal_id
  AND proposal.status <> 'REJECTED';

CREATE TEMP TABLE _xinlan_stale_trial_plan (
    tenant_id VARCHAR(32) NOT NULL,
    plan_id BIGINT NOT NULL,
    PRIMARY KEY (tenant_id, plan_id)
) ON COMMIT DROP;

INSERT INTO _xinlan_stale_trial_plan (tenant_id, plan_id)
SELECT plan.tenant_id, plan.id
FROM public.xinlan_schedule_plan plan
WHERE plan.status = 'TRIAL'
  -- 有方案确认审计的试排方案属于有效业务记录，不能清理。
  AND NOT EXISTS (
      SELECT 1
      FROM public.xinlan_schedule_change_audit audit
      WHERE audit.tenant_id = plan.tenant_id
        AND audit.plan_id = plan.id
        AND audit.change_type = 'BATCH_SCHEME_CONFIRMED'
  )
  -- 保护任何已锁定或已进入执行的任务。
  AND NOT EXISTS (
      SELECT 1
      FROM public.xinlan_schedule_task task
      WHERE task.tenant_id = plan.tenant_id
        AND task.plan_id = plan.id
        AND (
            task.lock_state = 'LOCKED'
            OR task.status IN ('RUNNING', 'IN_PROGRESS', 'COMPLETED', 'DONE')
        )
  );

DELETE FROM public.xinlan_resource_reservation reservation
USING _xinlan_stale_trial_plan stale,
      public.xinlan_schedule_task task
WHERE task.tenant_id = stale.tenant_id
  AND task.plan_id = stale.plan_id
  AND reservation.tenant_id = task.tenant_id
  AND reservation.task_id = task.id;

DELETE FROM public.xinlan_task_precedence precedence
USING _xinlan_stale_trial_plan stale,
      public.xinlan_schedule_task task
WHERE task.tenant_id = stale.tenant_id
  AND task.plan_id = stale.plan_id
  AND (
      precedence.predecessor_task_id = task.id
      OR precedence.successor_task_id = task.id
  );

DELETE FROM public.xinlan_mes_dispatch dispatch
USING _xinlan_stale_trial_plan stale
WHERE dispatch.tenant_id = stale.tenant_id
  AND dispatch.plan_id = stale.plan_id;

DELETE FROM public.xinlan_schedule_lock_event lock_event
USING _xinlan_stale_trial_plan stale
WHERE lock_event.tenant_id = stale.tenant_id
  AND lock_event.plan_id = stale.plan_id;

UPDATE public.xinlan_schedule_task task
SET status = 'CANCELLED',
    lock_state = 'UNLOCKED',
    updated_time = CURRENT_TIMESTAMP,
    version = COALESCE(task.version, 0) + 1
FROM _xinlan_stale_trial_plan stale
WHERE task.tenant_id = stale.tenant_id
  AND task.plan_id = stale.plan_id
  AND task.status NOT IN ('CANCELLED', 'CANCELED');

UPDATE public.xinlan_schedule_plan plan
SET status = 'CANCELLED',
    updated_time = CURRENT_TIMESTAMP
FROM _xinlan_stale_trial_plan stale
WHERE plan.tenant_id = stale.tenant_id
  AND plan.id = stale.plan_id
  AND plan.status = 'TRIAL';

COMMIT;
