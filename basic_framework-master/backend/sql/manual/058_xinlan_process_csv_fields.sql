-- Compatible with the nullable CSV fields already declared in the models.
-- No backfill, no changes to existing route parameters or schedule tasks.
BEGIN;
SET LOCAL lock_timeout='3s';
ALTER TABLE public.xinlan_process_route
    ADD COLUMN IF NOT EXISTS specification varchar(255);
ALTER TABLE public.xinlan_process_operation
    ADD COLUMN IF NOT EXISTS min_transfer_qty numeric(18,6),
    ADD COLUMN IF NOT EXISTS max_batch_qty numeric(18,6),
    ADD COLUMN IF NOT EXISTS loss_rate numeric(8,4);
COMMIT;
