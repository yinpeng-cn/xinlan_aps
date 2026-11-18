-- 鑫兰辅助排程：旧批次 / 演示数据清理前审计
--
-- 目的：
--   1. 找出生产订单与未取消批次数量不一致的数据；
--   2. 找出 public 中存在、但当前 clean staging 不再提供的批次；
--   3. 找出带有 DEMO / MOCK / 旧 APS 批次编号特征的数据；
--   4. 找出仍处于 TRIAL 且没有锁定或执行事实的旧排产方案。
--
-- 本脚本默认只读：事务最后 ROLLBACK，不会删除批次、订单、任务或审计记录。
-- 复核结果后，按业务确认的 batch_no / plan_id 编写单独的 APPLY 脚本，
-- 不要把“public 中没有 staging 对应行”直接等同于“可以删除”。

BEGIN;

CREATE TEMP TABLE _xinlan_batch_audit_candidates
ON COMMIT DROP
AS
WITH batch_totals AS (
    SELECT
        batch.tenant_id,
        batch.production_order_id,
        SUM(batch.quantity) FILTER (
            WHERE batch.status NOT IN ('CANCELLED', 'CANCELED')
        ) AS active_batch_quantity,
        COUNT(*) FILTER (
            WHERE batch.status NOT IN ('CANCELLED', 'CANCELED')
        ) AS active_batch_count,
        STRING_AGG(batch.batch_no, ', ' ORDER BY batch.batch_no) FILTER (
            WHERE batch.status NOT IN ('CANCELLED', 'CANCELED')
        ) AS active_batch_nos
    FROM public.xinlan_production_batch AS batch
    GROUP BY batch.tenant_id, batch.production_order_id
)
SELECT
    production_order.tenant_id,
    production_order.id AS production_order_id,
    production_order.production_order_no,
    production_order.quantity AS order_quantity,
    COALESCE(batch_totals.active_batch_quantity, 0) AS active_batch_quantity,
    COALESCE(batch_totals.active_batch_count, 0) AS active_batch_count,
    batch_totals.active_batch_nos,
    CASE
        WHEN COALESCE(batch_totals.active_batch_quantity, 0)
             <> production_order.quantity
            THEN 'ORDER_BATCH_QUANTITY_MISMATCH'
        WHEN production_order.production_order_no ILIKE 'MOCK-%'
            OR production_order.production_order_no ILIKE 'DEMO-%'
            OR production_order.production_order_no ILIKE 'MO-202608-%'
            THEN 'LEGACY_OR_DEMO_ORDER_NAME'
        ELSE 'REVIEW'
    END AS audit_reason
FROM public.xinlan_production_order AS production_order
LEFT JOIN batch_totals
  ON batch_totals.tenant_id = production_order.tenant_id
 AND batch_totals.production_order_id = production_order.id
WHERE production_order.tenant_id = '1'
  AND production_order.status NOT IN ('CANCELLED', 'CANCELED');

-- 1. 订单和当前未取消批次的数量核对。
SELECT
    tenant_id,
    production_order_id,
    production_order_no,
    order_quantity,
    active_batch_quantity,
    active_batch_count,
    active_batch_nos,
    audit_reason
FROM _xinlan_batch_audit_candidates
WHERE order_quantity <> active_batch_quantity
ORDER BY production_order_no;

-- 2. public 批次存在，但当前清洗层没有对应批次。
--    这类记录可能是历史人工确认、回灌或 ETL 保留事实，必须人工确认后再处理。
SELECT
    batch.tenant_id,
    batch.id AS batch_id,
    batch.batch_no,
    order_row.production_order_no,
    batch.quantity,
    batch.status,
    batch.updated_time,
    'PUBLIC_ONLY_NOT_IN_STG_CLEAN' AS audit_reason
FROM public.xinlan_production_batch AS batch
JOIN public.xinlan_production_order AS order_row
  ON order_row.tenant_id = batch.tenant_id
 AND order_row.id = batch.production_order_id
WHERE batch.tenant_id = '1'
  AND batch.status NOT IN ('CANCELLED', 'CANCELED')
  AND NOT EXISTS (
      SELECT 1
      FROM stg.stg_clean_production_batch AS clean_batch
      WHERE clean_batch.tenant_id = batch.tenant_id
        AND clean_batch.batch_no = batch.batch_no
  )
ORDER BY batch.updated_time NULLS FIRST, batch.batch_no;

-- 3. 编号特征审计：只标记候选，不自动删除。
SELECT
    batch.tenant_id,
    batch.id AS batch_id,
    batch.batch_no,
    order_row.production_order_no,
    batch.quantity,
    batch.status,
    CASE
        WHEN batch.batch_no ILIKE 'DEMO-%' THEN 'DEMO_BATCH_NO'
        WHEN batch.batch_no ILIKE 'MOCK-%' THEN 'MOCK_BATCH_NO'
        WHEN batch.batch_no ILIKE 'APS-PB-202608-%' THEN 'LEGACY_APS_BATCH_NO'
        ELSE 'REVIEW'
    END AS audit_reason
FROM public.xinlan_production_batch AS batch
JOIN public.xinlan_production_order AS order_row
  ON order_row.tenant_id = batch.tenant_id
 AND order_row.id = batch.production_order_id
WHERE batch.tenant_id = '1'
  AND batch.status NOT IN ('CANCELLED', 'CANCELED')
  AND (
      batch.batch_no ILIKE 'DEMO-%'
      OR batch.batch_no ILIKE 'MOCK-%'
      OR batch.batch_no ILIKE 'APS-PB-202608-%'
      OR order_row.production_order_no ILIKE 'MOCK-%'
      OR order_row.production_order_no ILIKE 'DEMO-%'
      OR order_row.production_order_no ILIKE 'MO-202608-%'
  )
ORDER BY batch.batch_no;

-- 4. 仍可清理候选的 TRIAL 排产方案。
--    已锁定、已执行或有确认审计的方案不列入候选。
SELECT
    plan.tenant_id,
    plan.id AS plan_id,
    plan.plan_no,
    plan.status,
    plan.created_time,
    COUNT(task.id) AS task_count,
    'STALE_TRIAL_PLAN_REVIEW' AS audit_reason
FROM public.xinlan_schedule_plan AS plan
LEFT JOIN public.xinlan_schedule_task AS task
  ON task.tenant_id = plan.tenant_id
 AND task.plan_id = plan.id
WHERE plan.tenant_id = '1'
  AND plan.status = 'TRIAL'
  AND NOT EXISTS (
      SELECT 1
      FROM public.xinlan_schedule_change_audit AS audit
      WHERE audit.tenant_id = plan.tenant_id
        AND audit.plan_id = plan.id
        AND audit.change_type = 'BATCH_SCHEME_CONFIRMED'
  )
  AND NOT EXISTS (
      SELECT 1
      FROM public.xinlan_schedule_task AS protected_task
      WHERE protected_task.tenant_id = plan.tenant_id
        AND protected_task.plan_id = plan.id
        AND (
            protected_task.lock_state = 'LOCKED'
            OR protected_task.status IN (
                'RUNNING', 'IN_PROGRESS', 'COMPLETED', 'DONE'
            )
        )
  )
GROUP BY plan.tenant_id, plan.id, plan.plan_no, plan.status, plan.created_time
ORDER BY plan.created_time NULLS FIRST, plan.id;

-- APPLY 模板（必须复制到单独脚本，填入人工确认过的 ID 后执行）：
--
-- BEGIN;
-- UPDATE public.xinlan_production_batch
-- SET status = 'CANCELLED',
--     updated_time = CURRENT_TIMESTAMP,
--     version = COALESCE(version, 0) + 1
-- WHERE tenant_id = '1'
--   AND batch_no IN ('人工确认的旧批次号')
--   AND status NOT IN ('COMPLETED', 'DONE', 'RUNNING', 'IN_PROGRESS');
--
-- UPDATE public.xinlan_schedule_task
-- SET status = 'CANCELLED',
--     lock_state = 'UNLOCKED',
--     updated_time = CURRENT_TIMESTAMP,
--     version = COALESCE(version, 0) + 1
-- WHERE tenant_id = '1'
--   AND plan_id IN (人工确认的 TRIAL 方案 ID)
--   AND status NOT IN ('COMPLETED', 'DONE', 'RUNNING', 'IN_PROGRESS');
--
-- UPDATE public.xinlan_schedule_plan
-- SET status = 'CANCELLED',
--     updated_time = CURRENT_TIMESTAMP
-- WHERE tenant_id = '1'
--   AND id IN (人工确认的 TRIAL 方案 ID)
--   AND status = 'TRIAL';
-- COMMIT;

ROLLBACK;
