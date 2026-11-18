-- Xinlan APS local demo data expansion.
-- Scope: business demo records only. System users, roles, permissions and tenants are untouched.
-- All rows created here use the DEMO- prefix and source_version DEMO-20260819.
-- This script is idempotent: running it again will not create duplicate DEMO records.

BEGIN;

-- Keep a database-side snapshot before the first expansion. It is a recovery reference,
-- not a table used by the application.
CREATE TABLE IF NOT EXISTS public.xinlan_demo_seed_backup_20260819 (
    table_name varchar(128) primary key,
    backed_up_at timestamptz not null default now(),
    row_data jsonb not null
);

DO $$
DECLARE item record;
DECLARE rows jsonb;
BEGIN
    FOR item IN
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = 'public'
          AND table_name LIKE 'xinlan_%'
          AND table_name <> 'xinlan_demo_seed_backup_20260819'
    LOOP
        IF NOT EXISTS (
            SELECT 1 FROM public.xinlan_demo_seed_backup_20260819 b
            WHERE b.table_name = item.table_name
        ) THEN
            EXECUTE format('SELECT coalesce(jsonb_agg(to_jsonb(t)), ''[]''::jsonb) FROM public.%I t', item.table_name)
            INTO rows;
            INSERT INTO public.xinlan_demo_seed_backup_20260819(table_name, row_data)
            VALUES (item.table_name, rows);
        END IF;
    END LOOP;
END $$;

-- More customer records for customer, order and progress-tracking pages.
INSERT INTO public.xinlan_customer
  (tenant_id, tenant_name, customer_code, customer_name, customer_level, region_code,
   priority_score, source_system, source_version, status)
SELECT '1', 'Demo Tenant',
       format('DEMO-CUS-%s', lpad(n::text, 2, '0')),
       format('Demo Textile Customer %s', lpad(n::text, 2, '0')),
       CASE WHEN n % 4 = 0 THEN 'A' WHEN n % 4 = 1 THEN 'B' ELSE 'C' END,
       CASE WHEN n % 3 = 0 THEN 'ZJ-SX' WHEN n % 3 = 1 THEN 'JS-SZ' ELSE 'ZJ-NB' END,
       55 + n * 3, 'DEMO', 'DEMO-20260819', 'ACTIVE'
FROM generate_series(1, 12) n
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_customer c
  WHERE c.tenant_id = '1' AND c.customer_code = format('DEMO-CUS-%s', lpad(n::text, 2, '0'))
);

-- Yarn master data covers sufficient, tight and shortage inventory cases.
INSERT INTO public.xinlan_material
  (tenant_id, tenant_name, material_code, material_name, material_type, specification,
   quantity_unit, status, source_system, source_version)
SELECT '1', 'Demo Tenant',
       format('DEMO-YARN-%s', lpad(n::text, 2, '0')),
       format('Demo Yarn %s', lpad(n::text, 2, '0')),
       'YARN',
       CASE n % 5 WHEN 0 THEN 'JC40S/2' WHEN 1 THEN 'C32S/1' WHEN 2 THEN 'T/C45S'
                     WHEN 3 THEN 'OE16S' ELSE '150D/48F' END,
       'KG', 'ACTIVE',
       CASE n % 4 WHEN 0 THEN 'Huafeng' WHEN 1 THEN 'Lutai' WHEN 2 THEN 'Jiangsu Textile' ELSE 'Zhejiang Yarn' END,
       'DEMO-20260819'
FROM generate_series(1, 24) n
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_material m
  WHERE m.tenant_id = '1' AND m.material_code = format('DEMO-YARN-%s', lpad(n::text, 2, '0'))
);

-- Product and process data. Every new product has its own route and three steps.
INSERT INTO public.xinlan_product
  (tenant_id, tenant_name, product_code, product_name, specification, default_color,
   color_family, dye_type, standard_width, width_unit, quantity_unit, status,
   source_system, source_version)
SELECT '1', 'Demo Tenant', format('DEMO-FAB-%s', lpad(n::text, 2, '0')),
       format('Demo Fabric %s', lpad(n::text, 2, '0')), '40S*40S / 133*72',
       CASE n % 4 WHEN 0 THEN 'NAVY' WHEN 1 THEN 'GRAY' WHEN 2 THEN 'WHITE' ELSE 'BLACK' END,
       CASE n % 4 WHEN 0 THEN 'BLUE' WHEN 1 THEN 'GRAY' WHEN 2 THEN 'WHITE' ELSE 'BLACK' END,
       'REACTIVE', 250, 'CM', 'M', 'ACTIVE', 'DEMO', 'DEMO-20260819'
FROM generate_series(1, 12) n
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_product p
  WHERE p.tenant_id = '1' AND p.product_code = format('DEMO-FAB-%s', lpad(n::text, 2, '0'))
);

INSERT INTO public.xinlan_process_route
  (tenant_id, tenant_name, route_code, route_version, product_id, effective_from,
   status, source_system, source_version)
SELECT '1', 'Demo Tenant', format('DEMO-ROUTE-%s', lpad(n::text, 2, '0')), 'V1', p.id,
       '2026-08-19 00:00+08', 'ACTIVE', 'DEMO', 'DEMO-20260819'
FROM generate_series(1, 12) n
JOIN public.xinlan_product p ON p.tenant_id = '1'
  AND p.product_code = format('DEMO-FAB-%s', lpad(n::text, 2, '0'))
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_process_route r
  WHERE r.tenant_id = '1' AND r.route_code = format('DEMO-ROUTE-%s', lpad(n::text, 2, '0')) AND r.route_version = 'V1'
);

INSERT INTO public.xinlan_process_operation
  (tenant_id, tenant_name, route_id, operation_id, seq_no, duration_mode, standard_qty,
   quantity_unit, standard_minutes, setup_minutes, changeover_minutes, min_transfer_minutes,
   resource_type, can_outsource, status)
SELECT '1', 'Demo Tenant', r.id, o.id, v.seq_no, 'BY_QUANTITY', 100, 'M',
       v.standard_minutes, 30, 15, v.transfer_minutes, 'MACHINE', FALSE, 'ACTIVE'
FROM generate_series(1, 12) n
JOIN public.xinlan_process_route r ON r.tenant_id = '1'
  AND r.route_code = format('DEMO-ROUTE-%s', lpad(n::text, 2, '0')) AND r.route_version = 'V1'
CROSS JOIN (VALUES ('MOCK-WEAVING', 1, 55, 30), ('MOCK-DYEING', 2, 70, 45), ('MOCK-FINISHING', 3, 35, 0))
  AS v(operation_code, seq_no, standard_minutes, transfer_minutes)
JOIN public.xinlan_operation o ON o.tenant_id = '1' AND o.operation_code = v.operation_code
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_process_operation po
  WHERE po.tenant_id = '1' AND po.route_id = r.id AND po.seq_no = v.seq_no
);

INSERT INTO public.xinlan_bom_item
  (tenant_id, tenant_name, product_id, bom_version, material_id, base_quantity,
   quantity_per, loss_rate, quantity_unit, issue_operation_id, status)
SELECT '1', 'Demo Tenant', p.id, 'V1', m.id, 100, 12 + (n % 3), 0.03, 'KG', o.id, 'ACTIVE'
FROM generate_series(1, 12) n
JOIN public.xinlan_product p ON p.tenant_id = '1' AND p.product_code = format('DEMO-FAB-%s', lpad(n::text, 2, '0'))
JOIN public.xinlan_material m ON m.tenant_id = '1' AND m.material_code = format('DEMO-YARN-%s', lpad((((n - 1) % 24) + 1)::text, 2, '0'))
JOIN public.xinlan_operation o ON o.tenant_id = '1' AND o.operation_code = 'MOCK-WEAVING'
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_bom_item b
  WHERE b.tenant_id = '1' AND b.product_id = p.id AND b.bom_version = 'V1' AND b.material_id = m.id
);

-- Equipment and weaving resources for normal, busy and fault states.
INSERT INTO public.xinlan_machine
  (tenant_id, tenant_name, machine_code, machine_name, workshop_id, production_line_code,
   machine_type, machine_model, batch_capacity, capacity_unit, min_width, max_width,
   priority_no, status, source_system, source_version)
SELECT '1', 'Demo Tenant', format('DEMO-MACHINE-%s', lpad(n::text, 2, '0')),
       format('Demo Machine %s', lpad(n::text, 2, '0')), w.id, format('DEMO-LINE-%s', ((n - 1) / 4 + 1)::int),
       CASE WHEN n <= 8 THEN 'WEAVING' ELSE 'DYEING' END, CASE WHEN n <= 8 THEN 'DEMO-ZA' ELSE 'DEMO-HT' END,
       100 + n * 5, 'M/H', CASE WHEN n <= 8 THEN 180 ELSE NULL END, CASE WHEN n <= 8 THEN 280 ELSE NULL END,
       100 + n, CASE WHEN n % 7 = 0 THEN 'MAINTENANCE' ELSE 'AVAILABLE' END, 'DEMO', 'DEMO-20260819'
FROM generate_series(1, 12) n
JOIN public.xinlan_workshop w ON w.tenant_id = '1'
  AND w.workshop_code = CASE WHEN n <= 8 THEN 'MOCK-WEAVE' ELSE 'MOCK-DYE' END
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_machine m
  WHERE m.tenant_id = '1' AND m.machine_code = format('DEMO-MACHINE-%s', lpad(n::text, 2, '0'))
);

INSERT INTO public.xinlan_beam
  (tenant_id, tenant_name, beam_code, beam_type, specification, capacity, capacity_unit,
   width, workshop_id, location_code, status)
SELECT '1', 'Demo Tenant', format('DEMO-BEAM-%s', lpad(n::text, 2, '0')), 'WARP',
       format('Demo %sS warp beam', 20 + n), 1400 + n * 50, 'M', 250, w.id,
       format('DEMO-BEAM-A%s', lpad(n::text, 2, '0')), CASE WHEN n % 4 = 0 THEN 'OCCUPIED' ELSE 'AVAILABLE' END
FROM generate_series(1, 12) n
JOIN public.xinlan_workshop w ON w.tenant_id = '1' AND w.workshop_code = 'MOCK-WEAVE'
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_beam b
  WHERE b.tenant_id = '1' AND b.beam_code = format('DEMO-BEAM-%s', lpad(n::text, 2, '0'))
);

INSERT INTO public.xinlan_comb
  (tenant_id, tenant_name, comb_code, comb_no, specification, width, workshop_id, location_code, status)
SELECT '1', 'Demo Tenant', format('DEMO-COMB-%s', lpad(n::text, 2, '0')),
       format('DEMO-%03s', n), format('%s dents / 10cm', 120 + n), 250, w.id,
       format('DEMO-COMB-A%s', lpad(n::text, 2, '0')), 'AVAILABLE'
FROM generate_series(1, 12) n
JOIN public.xinlan_workshop w ON w.tenant_id = '1' AND w.workshop_code = 'MOCK-WEAVE'
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_comb c
  WHERE c.tenant_id = '1' AND c.comb_code = format('DEMO-COMB-%s', lpad(n::text, 2, '0'))
);

-- Inventory has high, low and zero stock cases. A second lot tests multi-batch stock aggregation.
INSERT INTO public.xinlan_inventory_lot
  (tenant_id, tenant_name, lot_no, material_id, warehouse_code, location_code, on_hand_qty,
   quality_status, snapshot_at, source_system, source_version, status)
SELECT '1', 'Demo Tenant', format('DEMO-LOT-%s', lpad(n::text, 2, '0')), m.id,
       CASE WHEN n % 3 = 0 THEN 'WMS-B' ELSE 'WMS-A' END, format('A-%02s-01', n),
       CASE WHEN n % 6 = 0 THEN 0 WHEN n % 6 = 1 THEN 80 WHEN n % 6 = 2 THEN 260
            WHEN n % 6 = 3 THEN 720 WHEN n % 6 = 4 THEN 1400 ELSE 2800 END,
       'QUALIFIED', now(), 'DEMO', 'DEMO-20260819', 'AVAILABLE'
FROM generate_series(1, 24) n
JOIN public.xinlan_material m ON m.tenant_id = '1' AND m.material_code = format('DEMO-YARN-%s', lpad(n::text, 2, '0'))
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_inventory_lot l
  WHERE l.tenant_id = '1' AND l.lot_no = format('DEMO-LOT-%s', lpad(n::text, 2, '0'))
);

INSERT INTO public.xinlan_inventory_lot
  (tenant_id, tenant_name, lot_no, material_id, warehouse_code, location_code, on_hand_qty,
   quality_status, snapshot_at, source_system, source_version, status)
SELECT '1', 'Demo Tenant', format('DEMO-LOT-EXTRA-%s', lpad(n::text, 2, '0')), m.id,
       'WMS-A', format('A-%02s-02', n), 150 + n * 10, 'QUALIFIED', now(), 'DEMO', 'DEMO-20260819', 'AVAILABLE'
FROM generate_series(1, 8) n
JOIN public.xinlan_material m ON m.tenant_id = '1' AND m.material_code = format('DEMO-YARN-%s', lpad(n::text, 2, '0'))
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_inventory_lot l
  WHERE l.tenant_id = '1' AND l.lot_no = format('DEMO-LOT-EXTRA-%s', lpad(n::text, 2, '0'))
);

INSERT INTO public.xinlan_leftover_yarn_lot
  (tenant_id, tenant_name, leftover_lot_no, material_id, quantity, specification, quality_level,
   warehouse_code, location_code, snapshot_at, status)
SELECT '1', 'Demo Tenant', format('DEMO-LEFT-%s', lpad(n::text, 2, '0')), m.id,
       20 + n * 5, m.specification, CASE WHEN n % 5 = 0 THEN 'B' ELSE 'A' END,
       'WMS-A', format('LEFT-%02s', n), now(), 'AVAILABLE'
FROM generate_series(1, 14) n
JOIN public.xinlan_material m ON m.tenant_id = '1' AND m.material_code = format('DEMO-YARN-%s', lpad(n::text, 2, '0'))
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_leftover_yarn_lot l
  WHERE l.tenant_id = '1' AND l.leftover_lot_no = format('DEMO-LEFT-%s', lpad(n::text, 2, '0'))
);

INSERT INTO public.xinlan_in_transit_stock
  (tenant_id, tenant_name, shipment_no, purchase_order_no, material_id, supplier_code,
   quantity, expected_arrival_at, actual_received_qty, status, source_system, source_version)
SELECT '1', 'Demo Tenant', format('DEMO-SHIP-%s', lpad(n::text, 2, '0')),
       format('DEMO-PO-%s', lpad(n::text, 2, '0')), m.id, format('SUP-%02s', ((n - 1) % 6) + 1),
       300 + n * 20, now() + ((n - 7) || ' days')::interval,
       CASE WHEN n % 4 = 0 THEN 120 + n * 5 ELSE 0 END,
       CASE WHEN n % 5 = 0 THEN 'DELAYED' WHEN n % 4 = 0 THEN 'PART_RECEIVED' ELSE 'SHIPPED' END,
       'DEMO', 'DEMO-20260819'
FROM generate_series(1, 16) n
JOIN public.xinlan_material m ON m.tenant_id = '1' AND m.material_code = format('DEMO-YARN-%s', lpad(n::text, 2, '0'))
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_in_transit_stock s
  WHERE s.tenant_id = '1' AND s.shipment_no = format('DEMO-SHIP-%s', lpad(n::text, 2, '0'))
);

-- Purchase plan states: draft, submitted, ordered, partial received, received and cancelled.
INSERT INTO public.xinlan_purchase_requirement
  (tenant_id, tenant_name, requirement_no, material_id, batch_id, generated_plan_id,
   gross_required_qty, available_qty, shortage_qty, suggested_purchase_qty, received_qty,
   required_at, suggested_order_at, status)
SELECT '1', 'Demo Tenant', format('DEMO-PUR-%s', lpad(n::text, 2, '0')), m.id, NULL, NULL,
       600 + n * 40, CASE WHEN n % 6 = 0 THEN 0 ELSE 80 + n * 30 END,
       120 + n * 20, 300 + n * 40,
       CASE WHEN n % 6 = 3 THEN 150 + n * 20 WHEN n % 6 = 4 THEN 300 + n * 40 ELSE 0 END,
       now() + ((n - 9) || ' days')::interval, now() - ((n % 4) || ' days')::interval,
       CASE n % 6 WHEN 0 THEN 'PROPOSED' WHEN 1 THEN 'CONFIRMED' WHEN 2 THEN 'SENT'
                     WHEN 3 THEN 'PART_RECEIVED' WHEN 4 THEN 'RECEIVED' ELSE 'CANCELLED' END
FROM generate_series(1, 24) n
JOIN public.xinlan_material m ON m.tenant_id = '1' AND m.material_code = format('DEMO-YARN-%s', lpad(n::text, 2, '0'))
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_purchase_requirement r
  WHERE r.tenant_id = '1' AND r.requirement_no = format('DEMO-PUR-%s', lpad(n::text, 2, '0'))
);

-- Orders, production orders and batches make the order module usable with varied priorities and statuses.
INSERT INTO public.xinlan_sales_order
  (tenant_id, tenant_name, sales_order_no, customer_id, order_date, promised_date,
   priority_level, status, source_system, source_version, remark)
SELECT '1', 'Demo Tenant', format('DEMO-SO-%s', lpad(n::text, 3, '0')), c.id,
       current_date - (n % 12), current_date + (n - 8), ((n - 1) % 5) + 1,
       CASE WHEN n % 6 = 0 THEN 'PENDING' ELSE 'CONFIRMED' END, 'DEMO', 'DEMO-20260819',
       format('Demo order %s for front-end testing', n)
FROM generate_series(1, 24) n
JOIN public.xinlan_customer c ON c.tenant_id = '1' AND c.customer_code = format('DEMO-CUS-%s', lpad((((n - 1) % 12) + 1)::text, 2, '0'))
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_sales_order s
  WHERE s.tenant_id = '1' AND s.sales_order_no = format('DEMO-SO-%s', lpad(n::text, 3, '0'))
);

INSERT INTO public.xinlan_sales_order_line
  (tenant_id, tenant_name, sales_order_id, line_no, product_id, color_code, quantity, quantity_unit, status)
SELECT '1', 'Demo Tenant', s.id, 1, p.id,
       CASE n % 4 WHEN 0 THEN 'NAVY' WHEN 1 THEN 'GRAY' WHEN 2 THEN 'WHITE' ELSE 'BLACK' END,
       500 + n * 50, 'M', CASE WHEN n % 6 = 0 THEN 'PENDING' ELSE 'CONFIRMED' END
FROM generate_series(1, 24) n
JOIN public.xinlan_sales_order s ON s.tenant_id = '1' AND s.sales_order_no = format('DEMO-SO-%s', lpad(n::text, 3, '0'))
JOIN public.xinlan_product p ON p.tenant_id = '1' AND p.product_code = format('DEMO-FAB-%s', lpad((((n - 1) % 12) + 1)::text, 2, '0'))
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_sales_order_line l
  WHERE l.tenant_id = '1' AND l.sales_order_id = s.id AND l.line_no = 1
);

INSERT INTO public.xinlan_production_order
  (tenant_id, tenant_name, production_order_no, sales_order_line_id, quantity, quantity_unit,
   status, confirmed_by, confirmed_at)
SELECT '1', 'Demo Tenant', format('DEMO-MO-%s', lpad(n::text, 3, '0')), l.id,
       500 + n * 50, 'M', CASE WHEN n % 6 = 0 THEN 'DRAFT' ELSE 'CONFIRMED' END,
       CASE WHEN n % 6 = 0 THEN NULL ELSE 1 END, CASE WHEN n % 6 = 0 THEN NULL ELSE now() END
FROM generate_series(1, 24) n
JOIN public.xinlan_sales_order s ON s.tenant_id = '1' AND s.sales_order_no = format('DEMO-SO-%s', lpad(n::text, 3, '0'))
JOIN public.xinlan_sales_order_line l ON l.tenant_id = '1' AND l.sales_order_id = s.id AND l.line_no = 1
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_production_order p
  WHERE p.tenant_id = '1' AND p.production_order_no = format('DEMO-MO-%s', lpad(n::text, 3, '0'))
);

INSERT INTO public.xinlan_production_batch
  (tenant_id, tenant_name, batch_no, production_order_id, route_id, quantity, status, material_ready_at)
SELECT '1', 'Demo Tenant', format('DEMO-BATCH-%s', lpad(n::text, 3, '0')), o.id, r.id,
       500 + n * 50, CASE n % 4 WHEN 0 THEN 'MATERIAL_WAIT' WHEN 1 THEN 'READY' ELSE 'SCHEDULED' END,
       CASE WHEN n % 4 = 0 THEN NULL ELSE now() END
FROM generate_series(1, 24) n
JOIN public.xinlan_production_order o ON o.tenant_id = '1' AND o.production_order_no = format('DEMO-MO-%s', lpad(n::text, 3, '0'))
JOIN public.xinlan_process_route r ON r.tenant_id = '1'
  AND r.route_code = format('DEMO-ROUTE-%s', lpad((((n - 1) % 12) + 1)::text, 2, '0')) AND r.route_version = 'V1'
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_production_batch b
  WHERE b.tenant_id = '1' AND b.batch_no = format('DEMO-BATCH-%s', lpad(n::text, 3, '0'))
);

INSERT INTO public.xinlan_equipment_fault
  (tenant_id, tenant_name, fault_no, machine_id, fault_at, expected_recover_at,
   severity, status, fault_description)
SELECT '1', 'Demo Tenant', format('DEMO-FAULT-%s', lpad(n::text, 2, '0')), m.id,
       now() - (n || ' hours')::interval, now() + ((n + 2) || ' hours')::interval,
       CASE n % 3 WHEN 0 THEN 'HIGH' WHEN 1 THEN 'MEDIUM' ELSE 'LOW' END,
       CASE n % 3 WHEN 0 THEN 'ACCEPTED' WHEN 1 THEN 'RESTORED' ELSE 'REPORTED' END,
       format('Demo equipment fault %s', n)
FROM generate_series(1, 8) n
JOIN public.xinlan_machine m ON m.tenant_id = '1' AND m.machine_code = format('DEMO-MACHINE-%s', lpad(n::text, 2, '0'))
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_equipment_fault f
  WHERE f.tenant_id = '1' AND f.fault_no = format('DEMO-FAULT-%s', lpad(n::text, 2, '0'))
);

-- Scheduling data: several snapshots/plans plus tasks, reservations and production reports.
INSERT INTO public.xinlan_schedule_snapshot
  (tenant_id, tenant_name, snapshot_no, snapshot_at, data_watermark, config_version_id, status, source_summary)
SELECT '1', 'Demo Tenant', format('DEMO-SNAPSHOT-%s', lpad(n::text, 2, '0')),
       now() - ((4 - n) || ' days')::interval, 'DEMO-20260819', c.id,
       CASE WHEN n = 1 THEN 'ARCHIVED' ELSE 'READY' END,
       jsonb_build_object('orders', 24, 'batches', 24, 'machines', 12, 'seed', 'DEMO-20260819')
FROM generate_series(1, 3) n
LEFT JOIN public.xinlan_algorithm_config_version c ON c.tenant_id = '1' AND c.config_version = 'MOCK-CFG-V2'
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_schedule_snapshot s
  WHERE s.tenant_id = '1' AND s.snapshot_no = format('DEMO-SNAPSHOT-%s', lpad(n::text, 2, '0'))
);

INSERT INTO public.xinlan_schedule_plan
  (tenant_id, tenant_name, plan_no, plan_name, snapshot_id, config_version_id, status, version,
   objective_value, solver_status, generated_at, confirmed_at, confirmed_by, summary)
SELECT '1', 'Demo Tenant', format('DEMO-PLAN-%s', lpad(n::text, 2, '0')),
       format('Demo scheduling plan %s', n), s.id, s.config_version_id,
       CASE n WHEN 1 THEN 'CONFIRMED' WHEN 2 THEN 'DRAFT' ELSE 'PENDING' END, 1,
       80 + n * 4.5, 'FEASIBLE', now() - ((4 - n) || ' days')::interval,
       CASE WHEN n = 1 THEN now() - interval '2 days' ELSE NULL END,
       CASE WHEN n = 1 THEN 1 ELSE NULL END,
       jsonb_build_object('on_time_rate', 0.82 + n * 0.03, 'machine_utilization', 0.68 + n * 0.04, 'warning_count', n)
FROM generate_series(1, 3) n
JOIN public.xinlan_schedule_snapshot s ON s.tenant_id = '1'
  AND s.snapshot_no = format('DEMO-SNAPSHOT-%s', lpad(n::text, 2, '0'))
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_schedule_plan p
  WHERE p.tenant_id = '1' AND p.plan_no = format('DEMO-PLAN-%s', lpad(n::text, 2, '0'))
);

INSERT INTO public.xinlan_schedule_plan_metric
  (tenant_id, tenant_name, plan_id, metric_code, metric_name, metric_value, metric_unit)
SELECT '1', 'Demo Tenant', p.id, v.metric_code, v.metric_name, v.metric_value, v.metric_unit
FROM generate_series(1, 3) n
JOIN public.xinlan_schedule_plan p ON p.tenant_id = '1' AND p.plan_no = format('DEMO-PLAN-%s', lpad(n::text, 2, '0'))
CROSS JOIN (VALUES
  ('ON_TIME_RATE', 'On time rate', 92::numeric, '%'),
  ('MACHINE_UTILIZATION', 'Machine utilization', 78::numeric, '%'),
  ('WARNING_COUNT', 'Warning count', 3::numeric, 'count')
) AS v(metric_code, metric_name, metric_value, metric_unit)
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_schedule_plan_metric m
  WHERE m.tenant_id = '1' AND m.plan_id = p.id AND m.metric_code = v.metric_code
);

INSERT INTO public.xinlan_schedule_task
  (tenant_id, tenant_name, task_no, plan_id, batch_id, process_operation_id, machine_id, beam_id,
   start_at, end_at, status, lock_state, sequence_no, warning_text)
SELECT '1', 'Demo Tenant', format('DEMO-TASK-%s', lpad(n::text, 3, '0')), p.id, b.id, po.id, m.id,
       CASE WHEN n % 3 = 0 THEN be.id ELSE NULL END,
       now() + ((n - 8) || ' hours')::interval, now() + ((n - 2) || ' hours')::interval,
       CASE WHEN n % 5 = 0 THEN 'DELAYED' ELSE 'PLANNED' END,
       CASE WHEN n % 4 = 0 THEN 'LOCKED' ELSE 'UNLOCKED' END, 1,
       CASE WHEN n % 5 = 0 THEN 'Demo material or machine risk' ELSE NULL END
FROM generate_series(1, 24) n
JOIN public.xinlan_production_batch b ON b.tenant_id = '1' AND b.batch_no = format('DEMO-BATCH-%s', lpad(n::text, 3, '0'))
JOIN public.xinlan_schedule_plan p ON p.tenant_id = '1' AND p.plan_no = format('DEMO-PLAN-%s', lpad((((n - 1) % 3) + 1)::text, 2, '0'))
JOIN public.xinlan_process_route r ON r.id = b.route_id
JOIN public.xinlan_process_operation po ON po.tenant_id = '1' AND po.route_id = r.id AND po.seq_no = 1
JOIN public.xinlan_machine m ON m.tenant_id = '1' AND m.machine_code = format('DEMO-MACHINE-%s', lpad((((n - 1) % 8) + 1)::text, 2, '0'))
LEFT JOIN public.xinlan_beam be ON be.tenant_id = '1' AND be.beam_code = format('DEMO-BEAM-%s', lpad((((n - 1) % 12) + 1)::text, 2, '0'))
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_schedule_task t
  WHERE t.tenant_id = '1' AND t.task_no = format('DEMO-TASK-%s', lpad(n::text, 3, '0'))
);

INSERT INTO public.xinlan_resource_reservation
  (tenant_id, tenant_name, task_id, resource_type, resource_code, reserved_from, reserved_to, status)
SELECT '1', 'Demo Tenant', t.id, 'MACHINE', m.machine_code, t.start_at, t.end_at, 'HELD'
FROM generate_series(1, 24) n
JOIN public.xinlan_schedule_task t ON t.tenant_id = '1' AND t.task_no = format('DEMO-TASK-%s', lpad(n::text, 3, '0'))
JOIN public.xinlan_machine m ON m.id = t.machine_id
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_resource_reservation r
  WHERE r.tenant_id = '1' AND r.task_id = t.id AND r.resource_type = 'MACHINE'
);

INSERT INTO public.xinlan_resource_calendar
  (tenant_id, tenant_name, resource_type, resource_code, calendar_type, start_at, end_at,
   shift_name, reason, source_system, source_version, status)
SELECT '1', 'Demo Tenant', 'MACHINE', m.machine_code,
       CASE WHEN n % 5 = 0 THEN 'MAINTENANCE' ELSE 'WORK' END,
       current_date::timestamptz + ((n - 4) || ' days')::interval, current_date::timestamptz + ((n - 4) || ' days')::interval + interval '9 hours',
       CASE WHEN n % 5 = 0 THEN NULL ELSE 'Day shift' END,
       CASE WHEN n % 5 = 0 THEN 'Demo maintenance window' ELSE 'Demo production shift' END,
       'DEMO', 'DEMO-20260819', 'ACTIVE'
FROM generate_series(1, 12) n
JOIN public.xinlan_machine m ON m.tenant_id = '1' AND m.machine_code = format('DEMO-MACHINE-%s', lpad(n::text, 2, '0'))
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_resource_calendar c
  WHERE c.tenant_id = '1' AND c.resource_type = 'MACHINE' AND c.resource_code = m.machine_code
    AND c.start_at = current_date::timestamptz + ((n - 4) || ' days')::interval
);

INSERT INTO public.xinlan_production_report
  (tenant_id, tenant_name, report_no, task_id, batch_id, machine_id, report_type, reported_at,
   good_qty, scrap_qty, quantity_unit, is_valid, source_system, source_version)
SELECT '1', 'Demo Tenant', format('DEMO-RPT-%s', lpad(n::text, 3, '0')), t.id, t.batch_id, t.machine_id,
       CASE WHEN n % 3 = 0 THEN 'PROGRESS' ELSE 'START' END, t.start_at + interval '1 hour',
       CASE WHEN n % 3 = 0 THEN 100 + n * 8 ELSE 0 END, CASE WHEN n % 3 = 0 THEN n % 4 ELSE 0 END,
       'M', TRUE, 'DEMO', 'DEMO-20260819'
FROM generate_series(1, 16) n
JOIN public.xinlan_schedule_task t ON t.tenant_id = '1' AND t.task_no = format('DEMO-TASK-%s', lpad(n::text, 3, '0'))
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_production_report r
  WHERE r.tenant_id = '1' AND r.report_no = format('DEMO-RPT-%s', lpad(n::text, 3, '0'))
);

COMMIT;

-- Quick verification after execution:
-- SELECT material_type, count(*) FROM public.xinlan_material WHERE tenant_id = '1' GROUP BY material_type;
-- SELECT status, count(*) FROM public.xinlan_purchase_requirement WHERE tenant_id = '1' GROUP BY status;
-- SELECT count(*) FROM public.xinlan_sales_order WHERE tenant_id = '1';
