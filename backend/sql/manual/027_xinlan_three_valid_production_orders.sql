-- Xinlan V3.3.50 additive high-fidelity production-order fixtures.
--
-- This script adds three independent business scenarios to the local
-- PostgreSQL demo tenant. It does not rewrite existing orders, batches,
-- proposals, plans, or audit history.
--
-- Scenarios:
--   MO-202609-101: READY, 2 capacity batches, quantity conservation.
--   MO-202609-102: MATERIAL_WAIT with received material requirements.
--   MO-202609-103: MATERIAL_WAIT with an explicit yarn shortage risk.
--
-- The script is repeatable by business numbers. Explicit primary keys are
-- allocated from the current table maximum because older manual fixtures may
-- have left identity sequences behind the actual maximum id.

BEGIN;

SET LOCAL lock_timeout = '10s';

LOCK TABLE
  public.xinlan_sales_order,
  public.xinlan_sales_order_line,
  public.xinlan_production_order,
  public.xinlan_production_batch,
  public.xinlan_production_order_process_binding,
  public.xinlan_purchase_requirement
IN SHARE ROW EXCLUSIVE MODE;

CREATE TEMP TABLE _xinlan_new_order_def (
  sales_order_no VARCHAR(64) NOT NULL,
  production_order_no VARCHAR(64) NOT NULL,
  customer_code VARCHAR(64) NOT NULL,
  product_code VARCHAR(64) NOT NULL,
  route_code VARCHAR(64) NOT NULL,
  route_version VARCHAR(32) NOT NULL,
  color_code VARCHAR(32) NOT NULL,
  order_quantity NUMERIC(18, 3) NOT NULL,
  order_date DATE NOT NULL,
  promised_date DATE NOT NULL,
  priority_level INTEGER NOT NULL,
  salesperson_name VARCHAR(64),
  delivery_mode VARCHAR(64),
  remark TEXT,
  PRIMARY KEY (production_order_no)
) ON COMMIT DROP;

INSERT INTO _xinlan_new_order_def (
  sales_order_no, production_order_no, customer_code, product_code,
  route_code, route_version, color_code, order_quantity, order_date,
  promised_date, priority_level, salesperson_name, delivery_mode, remark
) VALUES
  (
    'SO-202609-101', 'MO-202609-101', 'CUS-001', 'FAB-202608-001',
    'ROUTE-013', 'V1', 'NAVY', 2400, DATE '2026-09-14', DATE '2026-09-22',
    8, 'Planner-01', 'Customer pickup',
    'V3.3.50 HF demo: ready normal order, 1200 + 1200 capacity batches.'
  ),
  (
    'SO-202609-102', 'MO-202609-102', 'CUS-002', 'FAB-202608-010',
    'ROUTE-016', 'V1', 'BLUE', 1800, DATE '2026-09-14', DATE '2026-09-24',
    6, 'Planner-02', 'Logistics delivery',
    'V3.3.50 HF demo: material-wait order with fully received requirements.'
  ),
  (
    'SO-202609-103', 'MO-202609-103', 'CUS-003', 'FAB-202608-032',
    'ROUTE-003', 'V1', 'WHITE', 2700, DATE '2026-09-14', DATE '2026-09-26',
    7, 'Planner-03', 'Logistics delivery',
    'V3.3.50 HF demo: material risk order, 1200 + 1200 + 300.'
  );

CREATE TEMP TABLE _xinlan_new_batch_def (
  production_order_no VARCHAR(64) NOT NULL,
  batch_no VARCHAR(64) NOT NULL,
  quantity NUMERIC(18, 3) NOT NULL,
  batch_status VARCHAR(20) NOT NULL,
  material_ready_at TIMESTAMPTZ,
  batch_seq INTEGER NOT NULL,
  PRIMARY KEY (batch_no)
) ON COMMIT DROP;

INSERT INTO _xinlan_new_batch_def (
  production_order_no, batch_no, quantity, batch_status,
  material_ready_at, batch_seq
) VALUES
  (
    'MO-202609-101', 'PB-202609-101-A', 1200, 'READY',
    CURRENT_TIMESTAMP, 1
  ),
  (
    'MO-202609-101', 'PB-202609-101-B', 1200, 'READY',
    CURRENT_TIMESTAMP, 2
  ),
  (
    'MO-202609-102', 'PB-202609-102-A', 1800, 'MATERIAL_WAIT',
    NULL, 1
  ),
  (
    'MO-202609-103', 'PB-202609-103-A', 1200, 'MATERIAL_WAIT',
    NULL, 1
  ),
  (
    'MO-202609-103', 'PB-202609-103-B', 1200, 'MATERIAL_WAIT',
    NULL, 2
  ),
  (
    'MO-202609-103', 'PB-202609-103-C', 300, 'MATERIAL_WAIT',
    NULL, 3
  );

CREATE TEMP TABLE _xinlan_new_sales_order (
  sales_order_no VARCHAR(64) PRIMARY KEY,
  id BIGINT NOT NULL
) ON COMMIT DROP;

WITH candidates AS (
  SELECT
    def.sales_order_no,
    customer.id AS customer_id,
    def.order_date,
    def.promised_date,
    def.priority_level,
    def.salesperson_name,
    def.delivery_mode,
    def.remark,
    COALESCE(base.max_id, 0)
      + ROW_NUMBER() OVER (ORDER BY def.sales_order_no) AS new_id
  FROM _xinlan_new_order_def def
  JOIN public.xinlan_customer customer
    ON customer.tenant_id = '1'
   AND customer.customer_code = def.customer_code
  CROSS JOIN (
    SELECT COALESCE(MAX(id), 0) AS max_id
    FROM public.xinlan_sales_order
  ) base
)
INSERT INTO public.xinlan_sales_order (
  id, tenant_id, tenant_name, sales_order_no, customer_id,
  order_date, promised_date, priority_level, status,
  source_system, source_version, remark, salesperson_name, delivery_mode,
  created_time, updated_time, version
)
SELECT
  candidates.new_id, '1', '玖蕴智能', candidates.sales_order_no,
  candidates.customer_id, candidates.order_date, candidates.promised_date,
  candidates.priority_level, 'CONFIRMED', 'ERP', 'HF-DEMO-V3.3.50',
  candidates.remark, candidates.salesperson_name, candidates.delivery_mode,
  CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 1
FROM candidates
WHERE NOT EXISTS (
  SELECT 1
  FROM public.xinlan_sales_order existing
  WHERE existing.tenant_id = '1'
    AND existing.sales_order_no = candidates.sales_order_no
);

INSERT INTO _xinlan_new_sales_order (sales_order_no, id)
SELECT sales_order_no, id
FROM public.xinlan_sales_order
WHERE tenant_id = '1'
  AND sales_order_no IN (
    SELECT sales_order_no FROM _xinlan_new_order_def
  );

CREATE TEMP TABLE _xinlan_new_sales_line (
  production_order_no VARCHAR(64) PRIMARY KEY,
  id BIGINT NOT NULL
) ON COMMIT DROP;

WITH candidates AS (
  SELECT
    def.production_order_no,
    sales_order.id AS sales_order_id,
    product.id AS product_id,
    def.color_code,
    def.order_quantity,
    COALESCE(base.max_id, 0)
      + ROW_NUMBER() OVER (ORDER BY def.production_order_no) AS new_id
  FROM _xinlan_new_order_def def
  JOIN _xinlan_new_sales_order sales_order_map
    ON sales_order_map.sales_order_no = def.sales_order_no
  JOIN public.xinlan_sales_order sales_order
    ON sales_order.tenant_id = '1'
   AND sales_order.id = sales_order_map.id
  JOIN public.xinlan_product product
    ON product.tenant_id = '1'
   AND product.product_code = def.product_code
  CROSS JOIN (
    SELECT COALESCE(MAX(id), 0) AS max_id
    FROM public.xinlan_sales_order_line
  ) base
)
INSERT INTO public.xinlan_sales_order_line (
  id, tenant_id, tenant_name, sales_order_id, line_no, product_id,
  color_code, quantity, quantity_unit, status,
  created_time, updated_time, version
)
SELECT
  candidates.new_id, '1', '玖蕴智能', candidates.sales_order_id, 1,
  candidates.product_id, candidates.color_code, candidates.order_quantity,
  'M', 'CONFIRMED', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 1
FROM candidates
WHERE NOT EXISTS (
  SELECT 1
  FROM public.xinlan_sales_order_line existing
  WHERE existing.tenant_id = '1'
    AND existing.sales_order_id = candidates.sales_order_id
    AND existing.line_no = 1
);

INSERT INTO _xinlan_new_sales_line (production_order_no, id)
SELECT def.production_order_no, line.id
FROM _xinlan_new_order_def def
JOIN _xinlan_new_sales_order sales_order
  ON sales_order.sales_order_no = def.sales_order_no
JOIN public.xinlan_sales_order_line line
  ON line.tenant_id = '1'
 AND line.sales_order_id = sales_order.id
 AND line.line_no = 1;

CREATE TEMP TABLE _xinlan_new_production_order (
  production_order_no VARCHAR(64) PRIMARY KEY,
  id BIGINT NOT NULL
) ON COMMIT DROP;

WITH candidates AS (
  SELECT
    def.production_order_no,
    line.id AS sales_order_line_id,
    def.order_quantity,
    COALESCE(base.max_id, 0)
      + ROW_NUMBER() OVER (ORDER BY def.production_order_no) AS new_id
  FROM _xinlan_new_order_def def
  JOIN _xinlan_new_sales_line line_map
    ON line_map.production_order_no = def.production_order_no
  JOIN public.xinlan_sales_order_line line
    ON line.tenant_id = '1'
   AND line.id = line_map.id
  CROSS JOIN (
    SELECT COALESCE(MAX(id), 0) AS max_id
    FROM public.xinlan_production_order
  ) base
)
INSERT INTO public.xinlan_production_order (
  id, tenant_id, tenant_name, production_order_no, sales_order_line_id,
  quantity, quantity_unit, status, confirmed_by, confirmed_at,
  created_time, updated_time, version
)
SELECT
  candidates.new_id, '1', '玖蕴智能', candidates.production_order_no,
  candidates.sales_order_line_id, candidates.order_quantity, 'M',
  'CONFIRMED', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 1
FROM candidates
WHERE NOT EXISTS (
  SELECT 1
  FROM public.xinlan_production_order existing
  WHERE existing.tenant_id = '1'
    AND existing.production_order_no = candidates.production_order_no
);

INSERT INTO _xinlan_new_production_order (production_order_no, id)
SELECT production_order_no, id
FROM public.xinlan_production_order
WHERE tenant_id = '1'
  AND production_order_no IN (
    SELECT production_order_no FROM _xinlan_new_order_def
  );

CREATE TEMP TABLE _xinlan_new_batch (
  batch_no VARCHAR(64) PRIMARY KEY,
  id BIGINT NOT NULL,
  production_order_no VARCHAR(64) NOT NULL
) ON COMMIT DROP;

WITH candidates AS (
  SELECT
    batch_def.batch_no,
    batch_def.production_order_no,
    production_order.id AS production_order_id,
    route.id AS route_id,
    batch_def.quantity,
    batch_def.batch_status,
    batch_def.material_ready_at,
    COALESCE(base.max_id, 0)
      + ROW_NUMBER() OVER (ORDER BY batch_def.batch_no) AS new_id
  FROM _xinlan_new_batch_def batch_def
  JOIN _xinlan_new_production_order production_order_map
    ON production_order_map.production_order_no = batch_def.production_order_no
  JOIN public.xinlan_production_order production_order
    ON production_order.tenant_id = '1'
   AND production_order.id = production_order_map.id
  JOIN _xinlan_new_order_def def
    ON def.production_order_no = batch_def.production_order_no
  JOIN public.xinlan_process_route route
    ON route.tenant_id = '1'
   AND route.route_code = def.route_code
   AND route.route_version = def.route_version
   AND route.status = 'ACTIVE'
  CROSS JOIN (
    SELECT COALESCE(MAX(id), 0) AS max_id
    FROM public.xinlan_production_batch
  ) base
)
INSERT INTO public.xinlan_production_batch (
  id, tenant_id, tenant_name, batch_no, production_order_id, route_id,
  quantity, status, material_ready_at,
  created_time, updated_time, version
)
SELECT
  candidates.new_id, '1', '玖蕴智能', candidates.batch_no,
  candidates.production_order_id, candidates.route_id, candidates.quantity,
  candidates.batch_status, candidates.material_ready_at,
  CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 1
FROM candidates
WHERE NOT EXISTS (
  SELECT 1
  FROM public.xinlan_production_batch existing
  WHERE existing.tenant_id = '1'
    AND existing.batch_no = candidates.batch_no
);

INSERT INTO _xinlan_new_batch (batch_no, id, production_order_no)
SELECT batch.batch_no, batch.id, batch_def.production_order_no
FROM _xinlan_new_batch_def batch_def
JOIN public.xinlan_production_batch batch
  ON batch.tenant_id = '1'
 AND batch.batch_no = batch_def.batch_no;

-- Every new order uses the already active product-route scheduling parameter.
DO $$
BEGIN
  IF EXISTS (
    SELECT 1
    FROM _xinlan_new_order_def def
    JOIN public.xinlan_product product
      ON product.tenant_id = '1'
     AND product.product_code = def.product_code
    JOIN public.xinlan_process_route route
      ON route.tenant_id = '1'
     AND route.route_code = def.route_code
     AND route.route_version = def.route_version
    LEFT JOIN public.xinlan_product_scheduling_parameter parameter
      ON parameter.tenant_id = '1'
     AND parameter.product_id = product.id
     AND parameter.route_id = route.id
     AND parameter.status = 'ACTIVE'
    WHERE parameter.id IS NULL
  ) THEN
    RAISE EXCEPTION 'A new production order has no active product-route scheduling parameter';
  END IF;
END $$;

WITH candidates AS (
  SELECT
    production_order.id AS production_order_id,
    route.id AS route_id,
    route.route_version,
    COALESCE(base.max_id, 0)
      + ROW_NUMBER() OVER (ORDER BY production_order.production_order_no) AS new_id
  FROM _xinlan_new_order_def def
  JOIN _xinlan_new_production_order production_order_map
    ON production_order_map.production_order_no = def.production_order_no
  JOIN public.xinlan_production_order production_order
    ON production_order.tenant_id = '1'
   AND production_order.id = production_order_map.id
  JOIN public.xinlan_process_route route
    ON route.tenant_id = '1'
   AND route.route_code = def.route_code
   AND route.route_version = def.route_version
   AND route.status = 'ACTIVE'
  CROSS JOIN (
    SELECT COALESCE(MAX(id), 0) AS max_id
    FROM public.xinlan_production_order_process_binding
  ) base
)
INSERT INTO public.xinlan_production_order_process_binding (
  id, tenant_id, tenant_name, production_order_id, route_id, route_version,
  technical_owner_name, bound_at, status, remark,
  created_time, updated_time, version
)
SELECT
  candidates.new_id, '1', '玖蕴智能', candidates.production_order_id,
  candidates.route_id, candidates.route_version, 'APS-TECH',
  CURRENT_TIMESTAMP, 'ACTIVE',
  'V3.3.50 HF demo binding: fixed product route from PLM.',
  CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 1
FROM candidates
WHERE NOT EXISTS (
  SELECT 1
  FROM public.xinlan_production_order_process_binding existing
  WHERE existing.tenant_id = '1'
    AND existing.production_order_id = candidates.production_order_id
);

-- Fully received requirements for MO-202609-102: no shortage, but the
-- production batch remains MATERIAL_WAIT until the confirmation workflow runs.
WITH batch_ref AS (
  SELECT batch.id AS batch_id
  FROM public.xinlan_production_batch batch
  JOIN _xinlan_new_batch_def def
    ON def.batch_no = batch.batch_no
  WHERE batch.tenant_id = '1'
    AND def.batch_no = 'PB-202609-102-A'
)
INSERT INTO public.xinlan_purchase_requirement (
  id, tenant_id, tenant_name, requirement_no, material_id, batch_id,
  gross_required_qty, available_qty, shortage_qty, suggested_purchase_qty,
  required_at, suggested_order_at, status, received_qty,
  created_time, updated_time, version
)
SELECT
  (SELECT COALESCE(MAX(id), 0) FROM public.xinlan_purchase_requirement)
    + ROW_NUMBER() OVER (ORDER BY req.requirement_no),
  '1', '玖蕴智能', req.requirement_no, material.id, batch_ref.batch_id,
  req.gross_required_qty, req.gross_required_qty, 0, 0,
  CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 'RECEIVED', req.gross_required_qty,
  CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 1
FROM (
  VALUES
    ('PUR-202609-102-YARN', 'YS-OE16S-006', 222.480::NUMERIC),
    ('PUR-202609-102-DYE', 'DYE-003', 15.120::NUMERIC)
) AS req(requirement_no, material_code, gross_required_qty)
JOIN public.xinlan_material material
  ON material.tenant_id = '1'
 AND material.material_code = req.material_code
CROSS JOIN batch_ref
WHERE NOT EXISTS (
  SELECT 1
  FROM public.xinlan_purchase_requirement existing
  WHERE existing.tenant_id = '1'
    AND existing.requirement_no = req.requirement_no
);

-- MO-202609-103 carries a real, inspectable yarn shortage. It remains a valid
-- risk-aware candidate for linked trial scheduling; formal start must wait for
-- actual material readiness.
WITH batch_ref AS (
  SELECT batch.id AS batch_id
  FROM public.xinlan_production_batch batch
  WHERE batch.tenant_id = '1'
    AND batch.batch_no = 'PB-202609-103-A'
)
INSERT INTO public.xinlan_purchase_requirement (
  id, tenant_id, tenant_name, requirement_no, material_id, batch_id,
  gross_required_qty, available_qty, shortage_qty, suggested_purchase_qty,
  required_at, suggested_order_at, status, received_qty,
  created_time, updated_time, version
)
SELECT
  (SELECT COALESCE(MAX(id), 0) FROM public.xinlan_purchase_requirement) + 1,
  '1', '玖蕴智能', 'PUR-202609-103-YARN', material.id, batch_ref.batch_id,
  148.320, 125.000, 23.320, 100.000,
  CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 'PROPOSED', 0,
  CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 1
FROM public.xinlan_material material
CROSS JOIN batch_ref
WHERE material.tenant_id = '1'
  AND material.material_code = 'YS-REC150D-097'
  AND NOT EXISTS (
    SELECT 1
    FROM public.xinlan_purchase_requirement existing
    WHERE existing.tenant_id = '1'
      AND existing.requirement_no = 'PUR-202609-103-YARN'
  );

-- Keep identity sequences usable after the explicit-id allocations.
SELECT setval(
  pg_get_serial_sequence('public.xinlan_sales_order', 'id'),
  GREATEST((SELECT COALESCE(MAX(id), 1) FROM public.xinlan_sales_order), 1),
  TRUE
);
SELECT setval(
  pg_get_serial_sequence('public.xinlan_sales_order_line', 'id'),
  GREATEST((SELECT COALESCE(MAX(id), 1) FROM public.xinlan_sales_order_line), 1),
  TRUE
);
SELECT setval(
  pg_get_serial_sequence('public.xinlan_production_order', 'id'),
  GREATEST((SELECT COALESCE(MAX(id), 1) FROM public.xinlan_production_order), 1),
  TRUE
);
SELECT setval(
  pg_get_serial_sequence('public.xinlan_production_batch', 'id'),
  GREATEST((SELECT COALESCE(MAX(id), 1) FROM public.xinlan_production_batch), 1),
  TRUE
);
SELECT setval(
  pg_get_serial_sequence('public.xinlan_production_order_process_binding', 'id'),
  GREATEST((SELECT COALESCE(MAX(id), 1) FROM public.xinlan_production_order_process_binding), 1),
  TRUE
);
SELECT setval(
  pg_get_serial_sequence('public.xinlan_purchase_requirement', 'id'),
  GREATEST((SELECT COALESCE(MAX(id), 1) FROM public.xinlan_purchase_requirement), 1),
  TRUE
);

COMMIT;
