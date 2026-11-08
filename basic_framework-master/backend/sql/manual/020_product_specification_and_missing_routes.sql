-- Standardize product specifications and add the five missing local demo routes.
-- Scope: tenant 1 only. This script does not update other product columns.
-- The routes and resource mappings are simulated development data, not ERP/PLM data.

BEGIN;

-- Keep a one-time backup of the values changed by this script.
CREATE TABLE IF NOT EXISTS public.xinlan_product_specification_backup_20260824 AS
SELECT id, tenant_id, specification
FROM public.xinlan_product
WHERE tenant_id = '1';

-- Use the agreed readable form: yarn/body specification / density specification.
-- Rows without a reliable density value are intentionally kept unchanged.
UPDATE public.xinlan_product
SET specification = CASE id
    WHEN 25 THEN 'T40S / 120*80'
    WHEN 26 THEN 'JC40S/2 / 200*100'
    WHEN 28 THEN 'CVC32S / 150*80'
    WHEN 29 THEN 'CVC45S / 110*76'
    WHEN 30 THEN 'B32S / 128*68'
    WHEN 31 THEN 'L16S / 110*70'
    WHEN 32 THEN '60S*60S / 200*100'
    WHEN 33 THEN '150D / 280T'
    WHEN 34 THEN '40S*40S / 133*72'
    WHEN 35 THEN '40S*40S / 133*72'
    ELSE specification
END
WHERE tenant_id = '1'
  AND id IN (25, 26, 28, 29, 30, 31, 32, 33, 34, 35);

-- Fail early instead of creating incomplete routes if the referenced demo data
-- has been removed from the development database.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM public.xinlan_product
        WHERE tenant_id = '1' AND id IN (1, 2, 3, 10, 11)
        GROUP BY tenant_id HAVING COUNT(*) = 5
    ) THEN
        RAISE EXCEPTION 'Expected products 1, 2, 3, 10, 11 were not found for tenant 1';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM public.xinlan_operation
        WHERE tenant_id = '1' AND id IN (1, 2, 3, 13)
        GROUP BY tenant_id HAVING COUNT(*) = 4
    ) THEN
        RAISE EXCEPTION 'Expected route operations 1, 2, 3, 13 were not found for tenant 1';
    END IF;
END $$;

-- Preserve the existing local tenant name and add one route per missing product.
INSERT INTO public.xinlan_process_route (
    id, tenant_id, tenant_name, route_code, route_version, product_id,
    effective_from, effective_to, status, source_system, source_version,
    created_time, updated_time, created_id, updated_id, version
)
SELECT
    (SELECT COALESCE(MAX(id), 0) FROM public.xinlan_process_route) +
        ROW_NUMBER() OVER (ORDER BY v.product_id),
    '1',
    (SELECT tenant_name FROM public.xinlan_process_route WHERE tenant_id = '1' ORDER BY id LIMIT 1),
    v.route_code,
    'V1',
    v.product_id,
    TIMESTAMPTZ '2026-08-24 00:00:00+08',
    NULL,
    'ACTIVE',
    'MANUAL',
    'V1',
    NOW(),
    NOW(),
    NULL,
    NULL,
    1
FROM (VALUES
    ('ROUTE-013', 1::bigint),
    ('ROUTE-014', 2::bigint),
    ('ROUTE-015', 3::bigint),
    ('ROUTE-016', 10::bigint),
    ('ROUTE-017', 11::bigint)
) AS v(route_code, product_id)
WHERE NOT EXISTS (
    SELECT 1 FROM public.xinlan_process_route existing
    WHERE existing.tenant_id = '1'
      AND existing.product_id = v.product_id
      AND existing.status = 'ACTIVE'
);

-- Products 1, 2, 10 and 11 use a reactive-dyeing route. Product 3 is white
-- and has dye_type NONE, so it intentionally skips the dyeing step.
WITH route_steps AS (
    SELECT * FROM (VALUES
        ('ROUTE-013', 1::bigint, 1, 13, 55, 30, 15, 30),
        ('ROUTE-013', 1::bigint, 2, 1, 120, 45, 25, 60),
        ('ROUTE-013', 1::bigint, 3, 2, 95, 40, 20, 45),
        ('ROUTE-013', 1::bigint, 4, 3, 80, 35, 20, 30),
        ('ROUTE-014', 2::bigint, 1, 13, 55, 30, 15, 30),
        ('ROUTE-014', 2::bigint, 2, 1, 120, 45, 25, 60),
        ('ROUTE-014', 2::bigint, 3, 2, 95, 40, 20, 45),
        ('ROUTE-014', 2::bigint, 4, 3, 80, 35, 20, 30),
        ('ROUTE-015', 3::bigint, 1, 13, 55, 30, 15, 30),
        ('ROUTE-015', 3::bigint, 2, 1, 120, 45, 25, 60),
        ('ROUTE-015', 3::bigint, 3, 3, 80, 35, 20, 30),
        ('ROUTE-016', 10::bigint, 1, 13, 55, 30, 15, 30),
        ('ROUTE-016', 10::bigint, 2, 1, 120, 45, 25, 60),
        ('ROUTE-016', 10::bigint, 3, 2, 95, 40, 20, 45),
        ('ROUTE-016', 10::bigint, 4, 3, 80, 35, 20, 30),
        ('ROUTE-017', 11::bigint, 1, 13, 55, 30, 15, 30),
        ('ROUTE-017', 11::bigint, 2, 1, 120, 45, 25, 60),
        ('ROUTE-017', 11::bigint, 3, 2, 95, 40, 20, 45),
        ('ROUTE-017', 11::bigint, 4, 3, 80, 35, 20, 30)
    ) AS x(route_code, product_id, seq_no, operation_id,
          standard_minutes, setup_minutes, changeover_minutes, transfer_minutes)
), missing_steps AS (
    SELECT rs.*
    FROM route_steps rs
    JOIN public.xinlan_process_route route
      ON route.tenant_id = '1' AND route.route_code = rs.route_code AND route.route_version = 'V1'
    WHERE NOT EXISTS (
        SELECT 1 FROM public.xinlan_process_operation step
        WHERE step.tenant_id = '1' AND step.route_id = route.id
          AND step.seq_no = rs.seq_no AND step.operation_id = rs.operation_id
    )
)
INSERT INTO public.xinlan_process_operation (
    id, tenant_id, tenant_name, route_id, operation_id, seq_no, duration_mode,
    standard_qty, quantity_unit, standard_minutes, setup_minutes,
    changeover_minutes, min_transfer_minutes, resource_type, can_outsource,
    outsource_lead_minutes, status, created_time, updated_time, created_id,
    updated_id, version
)
SELECT
    (SELECT COALESCE(MAX(id), 0) FROM public.xinlan_process_operation) +
        ROW_NUMBER() OVER (ORDER BY ms.route_code, ms.seq_no),
    '1',
    (SELECT tenant_name FROM public.xinlan_process_route WHERE tenant_id = '1' ORDER BY id LIMIT 1),
    route.id,
    ms.operation_id,
    ms.seq_no,
    'BY_QUANTITY',
    100,
    'M',
    ms.standard_minutes,
    ms.setup_minutes,
    ms.changeover_minutes,
    ms.transfer_minutes,
    'MACHINE',
    FALSE,
    NULL,
    'ACTIVE',
    NOW(),
    NOW(),
    NULL,
    NULL,
    1
FROM missing_steps ms
JOIN public.xinlan_process_route route
  ON route.tenant_id = '1' AND route.route_code = ms.route_code AND route.route_version = 'V1';

-- Link adjacent steps with finish-to-start dependencies inside each new route.
WITH ordered_steps AS (
    SELECT
        route.id AS route_id,
        step.operation_id AS predecessor_operation_id,
        LEAD(step.operation_id) OVER (
            PARTITION BY step.route_id ORDER BY step.seq_no
        ) AS successor_operation_id,
        step.min_transfer_minutes AS min_lag_minutes
    FROM public.xinlan_process_route route
    JOIN public.xinlan_process_operation step
      ON step.tenant_id = route.tenant_id AND step.route_id = route.id
    WHERE route.tenant_id = '1'
      AND route.route_code IN ('ROUTE-013', 'ROUTE-014', 'ROUTE-015', 'ROUTE-016', 'ROUTE-017')
      AND route.status = 'ACTIVE'
), missing_precedence AS (
    SELECT * FROM ordered_steps
    WHERE successor_operation_id IS NOT NULL
      AND NOT EXISTS (
          SELECT 1 FROM public.xinlan_process_operation_precedence p
          WHERE p.tenant_id = '1' AND p.route_id = ordered_steps.route_id
            AND p.predecessor_operation_id = ordered_steps.predecessor_operation_id
            AND p.successor_operation_id = ordered_steps.successor_operation_id
      )
)
INSERT INTO public.xinlan_process_operation_precedence (
    id, tenant_id, tenant_name, route_id, predecessor_operation_id,
    successor_operation_id, precedence_type, min_lag_minutes, max_lag_minutes,
    created_time, updated_time, created_id, updated_id, version
)
SELECT
    (SELECT COALESCE(MAX(id), 0) FROM public.xinlan_process_operation_precedence) +
        ROW_NUMBER() OVER (ORDER BY route_id, predecessor_operation_id),
    '1',
    (SELECT tenant_name FROM public.xinlan_process_route WHERE tenant_id = '1' ORDER BY id LIMIT 1),
    route_id,
    predecessor_operation_id,
    successor_operation_id,
    'FS',
    min_lag_minutes,
    NULL,
    NOW(),
    NOW(),
    NULL,
    NULL,
    1
FROM missing_precedence;

-- Add one preferred local machine for each new route step so the routes can be
-- used by the development scheduling screens.
WITH route_operations AS (
    SELECT DISTINCT route.product_id, step.operation_id
    FROM public.xinlan_process_route route
    JOIN public.xinlan_process_operation step
      ON step.tenant_id = route.tenant_id AND step.route_id = route.id
    WHERE route.tenant_id = '1'
      AND route.route_code IN ('ROUTE-013', 'ROUTE-014', 'ROUTE-015', 'ROUTE-016', 'ROUTE-017')
), defaults AS (
    SELECT * FROM (VALUES
        (13::bigint, 'WARP-01'::varchar, 0.90::numeric, 1800::numeric),
        (1::bigint, 'WEAVE-01'::varchar, 1.00::numeric, 1200::numeric),
        (2::bigint, 'DYE-01'::varchar, 0.95::numeric, 1200::numeric),
        (3::bigint, 'FIN-01'::varchar, 0.92::numeric, 1200::numeric)
    ) AS x(operation_id, resource_code, efficiency_factor, max_batch_qty)
)
INSERT INTO public.xinlan_product_resource_mapping (
    id, tenant_id, tenant_name, product_id, operation_id, resource_type,
    resource_code, mapping_type, efficiency_factor, min_batch_qty,
    max_batch_qty, effective_from, effective_to, status, created_time,
    updated_time, created_id, updated_id, version
)
SELECT
    (SELECT COALESCE(MAX(id), 0) FROM public.xinlan_product_resource_mapping) +
        ROW_NUMBER() OVER (ORDER BY ro.product_id, ro.operation_id),
    '1',
    (SELECT tenant_name FROM public.xinlan_process_route WHERE tenant_id = '1' ORDER BY id LIMIT 1),
    ro.product_id,
    ro.operation_id,
    'MACHINE',
    d.resource_code,
    'PREFERRED',
    d.efficiency_factor,
    100,
    d.max_batch_qty,
    NOW(),
    NULL,
    'ACTIVE',
    NOW(),
    NOW(),
    NULL,
    NULL,
    1
FROM route_operations ro
JOIN defaults d ON d.operation_id = ro.operation_id
WHERE NOT EXISTS (
    SELECT 1 FROM public.xinlan_product_resource_mapping m
    WHERE m.tenant_id = '1' AND m.product_id = ro.product_id
      AND m.operation_id = ro.operation_id AND m.resource_code = d.resource_code
);

COMMIT;
