-- Xinlan V3.3.50 split/merge proposal consistency repair.
-- Invalid legacy proposals are marked REJECTED for audit; order and batch facts are unchanged.
--
-- Rules:
-- 1. A merge source must be a current MATERIAL_WAIT batch with quantity > 0.
-- 2. Proposal item quantity must exactly match the current batch quantity.
-- 3. Active proposals that violate either rule must not be shown as page candidates.
--
-- This script is idempotent and does not overwrite REJECTED/CANCELLED records.
UPDATE public.xinlan_merge_proposal AS proposal
SET status = 'REJECTED',
    confirmed_reason = COALESCE(
        NULLIF(proposal.confirmed_reason, ''),
        'STALE_MERGE_PROPOSAL_QUANTITY_MISMATCH'
    )
WHERE proposal.tenant_id = '1'
  AND proposal.status IN ('PROPOSED', 'DRAFT', 'ACCEPTED', 'CONFIRMED', 'PRECONFIRMED')
  AND EXISTS (
      SELECT 1
      FROM public.xinlan_merge_proposal_item AS item
      WHERE item.tenant_id = proposal.tenant_id
        AND item.merge_proposal_id = proposal.id
        AND EXISTS (
            SELECT 1
            FROM public.xinlan_production_batch AS pending_batch
            WHERE pending_batch.tenant_id = item.tenant_id
              AND pending_batch.production_order_id = item.production_order_id
              AND pending_batch.status = 'MATERIAL_WAIT'
              AND pending_batch.quantity > 0
        )
        AND NOT EXISTS (
            SELECT 1
            FROM public.xinlan_production_batch AS current_batch
            WHERE current_batch.tenant_id = item.tenant_id
              AND current_batch.production_order_id = item.production_order_id
              AND current_batch.status = 'MATERIAL_WAIT'
              AND current_batch.quantity > 0
              AND current_batch.quantity = item.quantity
        )
  );
