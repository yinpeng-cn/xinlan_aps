-- Repair the development data for process-operation precedence.
-- Run manually against the local xinlan-schedule development database only.
-- The previous records reference deleted routes. This script backs them up and
-- rebuilds the active-route relationships from the actual step order.

BEGIN;

ALTER TABLE public.xinlan_process_operation_precedence
    ADD COLUMN IF NOT EXISTS precedence_type varchar(2) NOT NULL DEFAULT 'FS';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'xinlan_process_operation_precedence_type_check'
          AND conrelid = 'public.xinlan_process_operation_precedence'::regclass
    ) THEN
        ALTER TABLE public.xinlan_process_operation_precedence
            ADD CONSTRAINT xinlan_process_operation_precedence_type_check
            CHECK (precedence_type IN ('FS', 'SS', 'FF', 'SF'));
    END IF;
END $$;

-- A relation is unique within a route. The previous constraint omitted route_id.
ALTER TABLE public.xinlan_process_operation_precedence
    DROP CONSTRAINT IF EXISTS xinlan_process_operation_prec_tenant_id_predecessor_operati_key;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'xinlan_process_operation_precedence_route_key'
          AND conrelid = 'public.xinlan_process_operation_precedence'::regclass
    ) THEN
        ALTER TABLE public.xinlan_process_operation_precedence
            ADD CONSTRAINT xinlan_process_operation_precedence_route_key
            UNIQUE (
                tenant_id,
                route_id,
                predecessor_operation_id,
                successor_operation_id
            );
    END IF;
END $$;

-- Preserve the invalid historical rows before deleting them.
CREATE TABLE IF NOT EXISTS public.xinlan_process_operation_precedence_backup_20260824
AS
SELECT *
FROM public.xinlan_process_operation_precedence
WHERE tenant_id = '1'
  AND NOT EXISTS (
      SELECT 1
      FROM public.xinlan_process_route route
      WHERE route.id = xinlan_process_operation_precedence.route_id
        AND route.tenant_id = xinlan_process_operation_precedence.tenant_id
  );

-- The active routes and their ordered steps are the development data source.
-- Re-running this script yields the same generated relationships.
DELETE FROM public.xinlan_process_operation_precedence precedence
USING public.xinlan_process_route route
WHERE precedence.tenant_id = '1'
  AND precedence.route_id = route.id
  AND route.tenant_id = precedence.tenant_id
  AND route.status = 'ACTIVE';

DELETE FROM public.xinlan_process_operation_precedence precedence
WHERE precedence.tenant_id = '1'
  AND NOT EXISTS (
      SELECT 1
      FROM public.xinlan_process_route route
      WHERE route.id = precedence.route_id
        AND route.tenant_id = precedence.tenant_id
  );

WITH ordered_steps AS (
    SELECT
        step.tenant_id,
        route.tenant_name,
        step.route_id,
        step.operation_id AS predecessor_operation_id,
        LEAD(step.operation_id) OVER (
            PARTITION BY step.tenant_id, step.route_id
            ORDER BY step.seq_no, step.id
        ) AS successor_operation_id,
        COALESCE(step.min_transfer_minutes, 0) AS min_lag_minutes
    FROM public.xinlan_process_operation step
    JOIN public.xinlan_process_route route
      ON route.id = step.route_id
     AND route.tenant_id = step.tenant_id
    WHERE step.tenant_id = '1'
      AND route.status = 'ACTIVE'
)
INSERT INTO public.xinlan_process_operation_precedence (
    tenant_id,
    tenant_name,
    route_id,
    predecessor_operation_id,
    successor_operation_id,
    precedence_type,
    min_lag_minutes,
    max_lag_minutes,
    created_time,
    updated_time,
    version
)
SELECT
    tenant_id,
    tenant_name,
    route_id,
    predecessor_operation_id,
    successor_operation_id,
    'FS',
    min_lag_minutes,
    NULL,
    now(),
    now(),
    1
FROM ordered_steps
WHERE successor_operation_id IS NOT NULL;

COMMIT;
