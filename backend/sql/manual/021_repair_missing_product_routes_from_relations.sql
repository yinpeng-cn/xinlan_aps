-- Repair the five product routes from existing BOM and resource relations.
-- Scope: tenant 1 local development data only.
-- The route records keep their route codes; only their steps and dependent
-- development records are corrected.

BEGIN;

-- Keep a point-in-time backup before changing any route-related records.
CREATE TABLE IF NOT EXISTS public.xinlan_product_route_repair_backup_20260824 AS
SELECT *
FROM public.xinlan_process_route
WHERE tenant_id = '1'
  AND route_code IN ('ROUTE-013', 'ROUTE-014', 'ROUTE-015', 'ROUTE-016', 'ROUTE-017');

CREATE TABLE IF NOT EXISTS public.xinlan_product_operation_repair_backup_20260824 AS
SELECT step.*
FROM public.xinlan_process_operation step
JOIN public.xinlan_process_route route ON route.id = step.route_id
WHERE step.tenant_id = '1'
  AND route.route_code IN ('ROUTE-013', 'ROUTE-014', 'ROUTE-015', 'ROUTE-016', 'ROUTE-017');

CREATE TABLE IF NOT EXISTS public.xinlan_product_precedence_repair_backup_20260824 AS
SELECT precedence.*
FROM public.xinlan_process_operation_precedence precedence
JOIN public.xinlan_process_route route ON route.id = precedence.route_id
WHERE precedence.tenant_id = '1'
  AND route.route_code IN ('ROUTE-013', 'ROUTE-014', 'ROUTE-015', 'ROUTE-016', 'ROUTE-017');

CREATE TABLE IF NOT EXISTS public.xinlan_product_mapping_repair_backup_20260824 AS
SELECT *
FROM public.xinlan_product_resource_mapping
WHERE tenant_id = '1'
  AND product_id IN (1, 2, 3, 10, 11);

CREATE TABLE IF NOT EXISTS public.xinlan_batch_route_repair_backup_20260824 AS
SELECT *
FROM public.xinlan_production_batch
WHERE tenant_id = '1';

-- Validate the relation sources before making changes. The five products must
-- have BOM rows, and every referenced operation must exist in the operation
-- dictionary.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM (VALUES (1::bigint), (2::bigint), (3::bigint), (10::bigint), (11::bigint)) AS target(product_id)
        WHERE NOT EXISTS (
            SELECT 1
            FROM public.xinlan_bom_item bom
            WHERE bom.tenant_id = '1'
              AND bom.product_id = target.product_id
              AND bom.status = 'ACTIVE'
        )
    ) THEN
        RAISE EXCEPTION 'One or more target products has no active BOM row';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM (VALUES (1::bigint), (2::bigint), (3::bigint), (13::bigint), (14::bigint)) AS target(operation_id)
        WHERE NOT EXISTS (
            SELECT 1
            FROM public.xinlan_operation operation
            WHERE operation.tenant_id = '1'
              AND operation.id = target.operation_id
              AND operation.status = 'ACTIVE'
        )
    ) THEN
        RAISE EXCEPTION 'A required operation dictionary record is missing';
    END IF;
END $$;

-- Remove only the incorrect dependent rows belonging to these five routes.
DELETE FROM public.xinlan_process_operation_precedence precedence
USING public.xinlan_process_route route
WHERE precedence.tenant_id = '1'
  AND precedence.route_id = route.id
  AND route.tenant_id = '1'
  AND route.route_code IN ('ROUTE-013', 'ROUTE-014', 'ROUTE-015', 'ROUTE-016', 'ROUTE-017');

DELETE FROM public.xinlan_process_operation step
USING public.xinlan_process_route route
WHERE step.tenant_id = '1'
  AND step.route_id = route.id
  AND route.tenant_id = '1'
  AND route.route_code IN ('ROUTE-013', 'ROUTE-014', 'ROUTE-015', 'ROUTE-016', 'ROUTE-017');

-- The route steps are derived from the existing product BOM and the original
-- product-resource evidence: products 1/2 finish after dyeing, product 3 only
-- has the weaving operation, and products 10/11 use warping then drawing.
WITH route_steps(route_code, product_id, seq_no, operation_id,
                 standard_minutes, setup_minutes, changeover_minutes, transfer_minutes) AS (
    VALUES
        ('ROUTE-013', 1::bigint, 1, 1::bigint, 120, 45, 25, 60),
        ('ROUTE-013', 1::bigint, 2, 2::bigint, 95, 40, 20, 45),
        ('ROUTE-013', 1::bigint, 3, 3::bigint, 80, 35, 20, 30),
        ('ROUTE-014', 2::bigint, 1, 1::bigint, 120, 45, 25, 60),
        ('ROUTE-014', 2::bigint, 2, 2::bigint, 95, 40, 20, 45),
        ('ROUTE-014', 2::bigint, 3, 3::bigint, 80, 35, 20, 30),
        ('ROUTE-015', 3::bigint, 1, 1::bigint, 120, 45, 25, 60),
        ('ROUTE-016', 10::bigint, 1, 13::bigint, 55, 30, 15, 30),
        ('ROUTE-016', 10::bigint, 2, 14::bigint, 70, 30, 15, 45),
        ('ROUTE-017', 11::bigint, 1, 13::bigint, 55, 30, 15, 30),
        ('ROUTE-017', 11::bigint, 2, 14::bigint, 70, 30, 15, 45)
), numbered AS (
    SELECT route_steps.*, route.id AS route_id, route.tenant_name,
           ROW_NUMBER() OVER (ORDER BY route_steps.route_code, route_steps.seq_no) AS generated_id
    FROM route_steps
    JOIN public.xinlan_process_route route
      ON route.tenant_id = '1'
     AND route.route_code = route_steps.route_code
     AND route.route_version = 'V1'
     AND route.status = 'ACTIVE'
)
INSERT INTO public.xinlan_process_operation (
    id, tenant_id, tenant_name, route_id, operation_id, seq_no, duration_mode,
    standard_qty, quantity_unit, standard_minutes, setup_minutes,
    changeover_minutes, min_transfer_minutes, resource_type, can_outsource,
    outsource_lead_minutes, status, created_time, updated_time, created_id,
    updated_id, version
)
SELECT
    (SELECT COALESCE(MAX(id), 0) FROM public.xinlan_process_operation) + generated_id,
    '1', tenant_name, route_id, operation_id, seq_no, 'BY_QUANTITY', 100, 'M',
    standard_minutes, setup_minutes, changeover_minutes, transfer_minutes,
    'MACHINE', FALSE, NULL, 'ACTIVE', NOW(), NOW(), NULL, NULL, 1
FROM numbered;

-- Rebuild adjacent finish-to-start relationships from the corrected step order.
WITH ordered_steps AS (
    SELECT route.id AS route_id,
           route.tenant_name,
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
)
INSERT INTO public.xinlan_process_operation_precedence (
    tenant_id, tenant_name, route_id, predecessor_operation_id,
    successor_operation_id, precedence_type, min_lag_minutes, max_lag_minutes,
    created_time, updated_time, created_id, updated_id, version
)
SELECT '1', tenant_name, route_id, predecessor_operation_id,
       successor_operation_id, 'FS', min_lag_minutes, NULL,
       NOW(), NOW(), NULL, NULL, 1
FROM ordered_steps
WHERE successor_operation_id IS NOT NULL;

-- Rebuild mappings from actual machine codes, not placeholder resource codes.
DELETE FROM public.xinlan_product_resource_mapping
WHERE tenant_id = '1' AND product_id IN (1, 2, 3, 10, 11);

INSERT INTO public.xinlan_product_resource_mapping (
    tenant_id, tenant_name, product_id, operation_id, resource_type,
    resource_code, mapping_type, efficiency_factor, min_batch_qty,
    max_batch_qty, effective_from, effective_to, status, created_time,
    updated_time, version
)
SELECT
    '1', product.tenant_name, mapping.product_id, mapping.operation_id,
    'MACHINE', mapping.resource_code, mapping.mapping_type,
    mapping.efficiency_factor, 100, mapping.max_batch_qty, NOW(), NULL,
    'ACTIVE', NOW(), NOW(), 1
FROM (
    VALUES
        (1::bigint, 1::bigint, 'WEAVE-01'::varchar, 'PREFERRED'::varchar, 1.00::numeric, 1500::numeric),
        (1::bigint, 2::bigint, 'DYE-01'::varchar, 'PREFERRED'::varchar, 1.00::numeric, 1200::numeric),
        (1::bigint, 3::bigint, 'FIN-01'::varchar, 'PREFERRED'::varchar, 1.00::numeric, 2000::numeric),
        (2::bigint, 1::bigint, 'WEAVE-03'::varchar, 'PREFERRED'::varchar, 1.00::numeric, 1200::numeric),
        (2::bigint, 2::bigint, 'DYE-02'::varchar, 'PREFERRED'::varchar, 1.00::numeric, 1200::numeric),
        (2::bigint, 3::bigint, 'FIN-01'::varchar, 'PREFERRED'::varchar, 1.00::numeric, 2000::numeric),
        (3::bigint, 1::bigint, 'WEAVE-02'::varchar, 'PREFERRED'::varchar, 1.00::numeric, 1500::numeric),
        (10::bigint, 13::bigint, 'WARP-01'::varchar, 'PREFERRED'::varchar, 0.90::numeric, 1800::numeric),
        (10::bigint, 14::bigint, 'DRAW-01'::varchar, 'PREFERRED'::varchar, 0.88::numeric, 1800::numeric),
        (11::bigint, 13::bigint, 'WARP-01'::varchar, 'PREFERRED'::varchar, 0.90::numeric, 1800::numeric),
        (11::bigint, 14::bigint, 'DRAW-01'::varchar, 'PREFERRED'::varchar, 0.88::numeric, 1800::numeric)
) AS mapping(product_id, operation_id, resource_code, mapping_type,
            efficiency_factor, max_batch_qty)
JOIN public.xinlan_product product
  ON product.tenant_id = '1' AND product.id = mapping.product_id
JOIN public.xinlan_machine machine
  ON machine.tenant_id = '1'
 AND machine.machine_code = mapping.resource_code;

-- Reconnect production batches through their real production-order product.
-- This also repairs old batches that still point at deleted route IDs.
UPDATE public.xinlan_production_batch batch
SET route_id = route.id,
    updated_time = NOW(),
    version = COALESCE(batch.version, 0) + 1
FROM public.xinlan_production_order production_order
JOIN public.xinlan_sales_order_line order_line
  ON order_line.tenant_id = production_order.tenant_id
 AND order_line.id = production_order.sales_order_line_id
JOIN public.xinlan_process_route route
  ON route.tenant_id = production_order.tenant_id
 AND route.product_id = order_line.product_id
 AND route.status = 'ACTIVE'
WHERE batch.tenant_id = '1'
  AND batch.production_order_id = production_order.id;

COMMIT;
