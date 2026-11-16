-- Repair local development data for the product-resource mapping page.
-- This script preserves the historical tenant-1 mappings once, then rebuilds
-- mappings from the active routes and their actual operation steps.

BEGIN;

CREATE TABLE IF NOT EXISTS public.xinlan_product_resource_mapping_backup_20260824
AS
SELECT *
FROM public.xinlan_product_resource_mapping
WHERE tenant_id = '1';

-- The original demo data had no dedicated resources for warping, drawing, or
-- packaging. These local simulated machines make those route steps explicit.
INSERT INTO public.xinlan_machine (
    tenant_id, tenant_name, machine_code, machine_name, workshop_id,
    production_line_code, machine_type, machine_model, batch_capacity,
    capacity_unit, priority_no, status, source_system, source_version,
    created_time, updated_time, version
)
SELECT
    '1',
    source.tenant_name,
    source.machine_code,
    source.machine_name,
    source.workshop_id,
    source.production_line_code,
    source.machine_type,
    source.machine_model,
    source.batch_capacity,
    'M/H',
    source.priority_no,
    'AVAILABLE',
    'MANUAL',
    'V1',
    now(),
    now(),
    1
FROM (
    SELECT
        route.tenant_name,
        value.machine_code,
        value.machine_name,
        workshop.id AS workshop_id,
        value.production_line_code,
        value.machine_type,
        value.machine_model,
        value.batch_capacity,
        value.priority_no
    FROM (
        SELECT tenant_id, tenant_name
        FROM public.xinlan_process_route
        WHERE tenant_id = '1'
        ORDER BY id
        LIMIT 1
    ) AS route
    CROSS JOIN (
        VALUES
            ('WARP-01', 'Warping machine 01', 'WEAVE-L1', 'WARPING', 'WARP-DEMO', 180.0, 201, 'WEAVE-WS-02'),
            ('DRAW-01', 'Drawing machine 01', 'WEAVE-L1', 'DRAWING', 'DRAW-DEMO', 160.0, 202, 'WEAVE-WS-02'),
            ('PACK-01', 'Packaging machine 01', 'FIN-L1', 'PACKAGING', 'PACK-DEMO', 250.0, 203, 'FIN-WS-01')
    ) AS value(
        machine_code, machine_name, production_line_code, machine_type,
        machine_model, batch_capacity, priority_no, workshop_code
    )
    JOIN public.xinlan_workshop workshop
      ON workshop.tenant_id = route.tenant_id
     AND workshop.workshop_code = value.workshop_code
) AS source
WHERE NOT EXISTS (
    SELECT 1
    FROM public.xinlan_machine machine
    WHERE machine.tenant_id = '1'
      AND machine.machine_code = source.machine_code
);

-- The previous rows referenced products that are no longer in the active
-- process routes. Rebuild only this local development tenant's mappings.
DELETE FROM public.xinlan_product_resource_mapping
WHERE tenant_id = '1';

WITH active_steps AS (
    SELECT DISTINCT
        route.tenant_id,
        route.tenant_name,
        route.product_id,
        step.operation_id
    FROM public.xinlan_process_route route
    JOIN public.xinlan_process_operation step
      ON step.route_id = route.id
     AND step.tenant_id = route.tenant_id
    WHERE route.tenant_id = '1'
      AND route.status = 'ACTIVE'
      AND step.status = 'ACTIVE'
), mapping_defaults AS (
    SELECT *
    FROM (
        VALUES
            (1::bigint,  'WEAVE-01'::varchar,  'PREFERRED'::varchar, 1.00::numeric, 100.0::numeric, 1200.0::numeric),
            (2::bigint,  'DYE-01'::varchar,    'PREFERRED'::varchar, 0.95::numeric, 100.0::numeric, 1200.0::numeric),
            (3::bigint,  'FIN-01'::varchar,    'PREFERRED'::varchar, 0.92::numeric, 100.0::numeric, 1200.0::numeric),
            (13::bigint, 'WARP-01'::varchar,   'PREFERRED'::varchar, 0.90::numeric, 100.0::numeric, 1800.0::numeric),
            (14::bigint, 'DRAW-01'::varchar,   'PREFERRED'::varchar, 0.88::numeric, 100.0::numeric, 1800.0::numeric),
            (15::bigint, 'PACK-01'::varchar,   'PREFERRED'::varchar, 0.96::numeric, 100.0::numeric, 1800.0::numeric)
    ) AS value(
        operation_id, resource_code, mapping_type, efficiency_factor,
        min_batch_qty, max_batch_qty
    )
)
INSERT INTO public.xinlan_product_resource_mapping (
    tenant_id, tenant_name, product_id, operation_id, resource_type,
    resource_code, mapping_type, efficiency_factor, min_batch_qty,
    max_batch_qty, effective_from, effective_to, status, created_time,
    updated_time, version
)
SELECT
    step.tenant_id,
    step.tenant_name,
    step.product_id,
    step.operation_id,
    'MACHINE',
    mapping.resource_code,
    mapping.mapping_type,
    mapping.efficiency_factor,
    mapping.min_batch_qty,
    mapping.max_batch_qty,
    now(),
    NULL,
    'ACTIVE',
    now(),
    now(),
    1
FROM active_steps step
JOIN mapping_defaults mapping
  ON mapping.operation_id = step.operation_id
JOIN public.xinlan_machine machine
  ON machine.tenant_id = step.tenant_id
 AND machine.machine_code = mapping.resource_code
 AND machine.status = 'AVAILABLE';

COMMIT;
