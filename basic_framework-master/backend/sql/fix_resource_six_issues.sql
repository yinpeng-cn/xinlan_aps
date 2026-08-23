-- Purpose: repair the six resource-master demo-data issues reported on 2026-08-21.
-- Scope: tenant 1 only.  It deliberately does not alter table structures or primary keys.
-- A COPY-format backup is created before this script is executed.

BEGIN;

-- 1. Restore the operation names that were accidentally stored as question marks.
UPDATE xinlan_operation
SET operation_name = CASE operation_code
    WHEN 'OP-001' THEN '织造'
    WHEN 'OP-002' THEN '染整'
    WHEN 'OP-003' THEN '后整理'
    WHEN 'OP-004' THEN '整经'
    WHEN 'OP-005' THEN '验布'
    WHEN 'OP-006' THEN '包装'
END,
description = CASE operation_code
    WHEN 'OP-001' THEN '按工艺参数完成坯布织造'
    WHEN 'OP-002' THEN '完成染色和整理前处理'
    WHEN 'OP-003' THEN '完成定型、柔软等后整理'
    WHEN 'OP-004' THEN '按工艺要求完成整经'
    WHEN 'OP-005' THEN '完成外观和质量检验'
    WHEN 'OP-006' THEN '完成成品包装入库'
END
WHERE tenant_id = '1' AND operation_code IN ('OP-001', 'OP-002', 'OP-003', 'OP-004', 'OP-005', 'OP-006');

-- 2. Repair beam types and workshop names.  Codes and IDs remain unchanged.
UPDATE xinlan_workshop
SET workshop_name = CASE id
    WHEN 1 THEN '织造车间 01'
    WHEN 10 THEN '织造车间 02'
    ELSE workshop_name
END
WHERE tenant_id = '1' AND id IN (1, 10);

UPDATE xinlan_beam
SET beam_type = '织轴-' || lpad(id::text, 3, '0'),
    specification = CASE
        WHEN beam_code IN ('BEAM-001', 'BEAM-002', 'BEAM-003') THEN '2.3米 · 40S棉纱 · 织造'
        WHEN beam_code IN ('BEAM-004', 'BEAM-005') THEN '2.5米 · 32S棉纱 · 织造'
        ELSE '2.5米 · C40S棉纱 · 织造'
    END
WHERE tenant_id = '1';

-- 3. Use one human-readable reed specification rule: width · reed number · drawing-in.
UPDATE xinlan_comb
SET comb_no = '钢筘-' || lpad(id::text, 3, '0'),
    specification = CASE id
        WHEN 1 THEN '2.5米 · 133# · 2穿'
        WHEN 2 THEN '2.5米 · 128# · 2穿'
        WHEN 9 THEN '2.5米 · 130# · 2穿'
        WHEN 10 THEN '2.5米 · 128# · 4穿'
        WHEN 23 THEN '2.5米 · 80# · 2穿'
        WHEN 24 THEN '2.5米 · 82# · 2穿'
        WHEN 25 THEN '2.5米 · 84# · 2穿'
        WHEN 26 THEN '2.5米 · 86# · 2穿'
        WHEN 27 THEN '2.5米 · 88# · 2穿'
        WHEN 28 THEN '2.5米 · 90# · 2穿'
        WHEN 29 THEN '2.5米 · 92# · 4穿'
        WHEN 30 THEN '2.5米 · 94# · 4穿'
        WHEN 31 THEN '2.5米 · 96# · 4穿'
        WHEN 32 THEN '2.5米 · 100# · 4穿'
        WHEN 33 THEN '2.5米 · 68# · 4穿'
        WHEN 34 THEN '2.5米 · 72# · 4穿'
        ELSE specification
    END
WHERE tenant_id = '1';

-- 4. Keep eight yarn purchase examples.  The status distribution is intentional:
-- draft/submitted (no purchase order yet), ordered, partial receipt, full receipt, and overdue risk.
DELETE FROM xinlan_in_transit_stock t
USING xinlan_material m
WHERE t.tenant_id = '1' AND m.id = t.material_id AND m.material_type = 'YARN';

DELETE FROM xinlan_yarn_reservation r
USING xinlan_material m
WHERE r.tenant_id = '1' AND m.id = r.material_id AND m.material_type = 'YARN';

DELETE FROM xinlan_purchase_requirement p
USING xinlan_material m
WHERE p.tenant_id = '1' AND m.id = p.material_id AND m.material_type = 'YARN';

DELETE FROM xinlan_inventory_lot l
USING xinlan_material m
WHERE l.tenant_id = '1' AND m.id = l.material_id AND m.material_type = 'YARN'
  AND m.material_code IN ('YS-001', 'YS-002', 'YS-003', 'YS-004', 'YS-005', 'YS-006', 'YS-007', 'YS-008');

INSERT INTO xinlan_inventory_lot (
    tenant_id, tenant_name, lot_no, material_id, warehouse_code, location_code,
    on_hand_qty, quality_status, snapshot_at, source_system, source_version, status
)
SELECT '1', '玖蕴智能', 'LOT-20260821-' || m.material_code, m.id, 'WH-RAW', 'A-01', v.stock,
       'QUALIFIED', now(), 'MOCK', 'SIX-ISSUES-FIX', 'AVAILABLE'
FROM (VALUES
    ('YS-001', 5000.0), ('YS-002', 1200.0), ('YS-003', 200.0), ('YS-004', 600.0),
    ('YS-005', 500.0), ('YS-006', 2000.0), ('YS-007', 800.0), ('YS-008', 300.0)
) AS v(material_code, stock)
JOIN xinlan_material m ON m.tenant_id = '1' AND m.material_code = v.material_code;

INSERT INTO xinlan_purchase_requirement (
    tenant_id, tenant_name, requirement_no, material_id, batch_id, generated_plan_id,
    gross_required_qty, available_qty, shortage_qty, suggested_purchase_qty, adjusted_purchase_qty,
    received_qty, required_at, suggested_order_at, status
)
SELECT '1', '玖蕴智能', v.plan_no, m.id, NULL, NULL,
       v.demand, v.available_qty, v.shortage, v.purchase_qty, NULL, v.received_qty,
       v.required_at, now(), v.status
FROM (VALUES
    ('YARN-PLAN-001', 'YS-001', 800.0, 5000.0, 0.0,    800.0, 800.0, now() + interval '4 days',  'RECEIVED'),
    ('YARN-PLAN-002', 'YS-002', 500.0, 1200.0, 250.0,  250.0, 0.0,   now() + interval '3 days',  'PROPOSED'),
    ('YARN-PLAN-003', 'YS-003', 2000.0, 200.0, 1800.0, 1800.0, 0.0, now() + interval '2 days',  'PROPOSED'),
    ('YARN-PLAN-004', 'YS-004', 1600.0, 600.0, 1000.0, 1800.0, 0.0, now() + interval '5 days',  'SENT'),
    ('YARN-PLAN-005', 'YS-005', 1300.0, 500.0, 800.0,  1300.0, 600.0, now() + interval '2 days','PART_RECEIVED'),
    ('YARN-PLAN-006', 'YS-006', 500.0, 2000.0, 0.0,    500.0, 500.0, now() + interval '6 days',  'RECEIVED'),
    ('YARN-PLAN-007', 'YS-007', 1100.0, 800.0, 300.0,  500.0, 0.0,   now() + interval '4 days',  'CONFIRMED'),
    ('YARN-PLAN-008', 'YS-008', 1600.0, 300.0, 1300.0, 1500.0, 0.0, now() - interval '2 days',  'SENT')
) AS v(plan_no, material_code, demand, available_qty, shortage, purchase_qty, received_qty, required_at, status)
JOIN xinlan_material m ON m.tenant_id = '1' AND m.material_code = v.material_code;

INSERT INTO xinlan_in_transit_stock (
    tenant_id, tenant_name, shipment_no, purchase_order_no, material_id, supplier_code,
    quantity, expected_arrival_at, actual_received_qty, status, source_system, source_version
)
SELECT '1', '玖蕴智能', v.shipment_no, v.purchase_order_no, m.id, 'SUP-001',
       v.quantity, v.arrival_at, v.received_qty, v.status, 'MOCK', 'SIX-ISSUES-FIX'
FROM (VALUES
    ('SHIP-001', 'PO-PLAN-004', 'YS-004', 1800.0, 0.0,   now() + interval '5 days', 'SHIPPED'),
    ('SHIP-002', 'PO-PLAN-005', 'YS-005', 1300.0, 600.0, now() + interval '2 days', 'PART_RECEIVED'),
    ('SHIP-003', 'PO-PLAN-008', 'YS-008', 1500.0, 0.0,   now() - interval '2 days', 'DELAYED')
) AS v(shipment_no, purchase_order_no, material_code, quantity, received_qty, arrival_at, status)
JOIN xinlan_material m ON m.tenant_id = '1' AND m.material_code = v.material_code;

-- The stock-warning page predicts risk from future production reservations,
-- rather than directly from purchase-plan shortage_qty.  Keep three small,
-- readable scenarios so the page can demonstrate sufficient/tight/shortage.
INSERT INTO xinlan_yarn_reservation (
    tenant_id, material_id, production_order_no, product_name, yarn_usage,
    reserved_qty, planned_use_at, status
)
SELECT '1', m.id, v.production_order_no, v.product_name, v.yarn_usage,
       v.reserved_qty, now() + v.use_after, v.status
FROM (VALUES
    ('YS-001', 'MO-YARN-001', 'Mock sufficient order', 'BOTH', 400.0,  interval '2 days', 'LOCKED'),
    ('YS-003', 'MO-YARN-003', 'Mock tight order',      'BOTH', 120.0,  interval '2 days', 'LOCKED'),
    ('YS-008', 'MO-YARN-008', 'Mock shortage order',   'BOTH', 1700.0, interval '1 day',  'LOCKED')
) AS v(material_code, production_order_no, product_name, yarn_usage, reserved_qty, use_after, status)
JOIN xinlan_material m ON m.tenant_id = '1' AND m.material_code = v.material_code;

COMMIT;

-- Windows shells can use a legacy code page.  Keep the following corrective
-- values as PostgreSQL Unicode escapes so repeated execution cannot turn the
-- Chinese beam/reed labels into question marks.
BEGIN;

UPDATE xinlan_beam
SET beam_type = U&'\7EC7\8F74-' || lpad(id::text, 3, '0'),
    specification = CASE
        WHEN beam_code IN ('BEAM-001', 'BEAM-002', 'BEAM-003')
            THEN U&'2.3\7C73 \00B7 40S\68C9\7EB1 \00B7 \7EC7\9020'
        WHEN beam_code IN ('BEAM-004', 'BEAM-005')
            THEN U&'2.5\7C73 \00B7 32S\68C9\7EB1 \00B7 \7EC7\9020'
        ELSE U&'2.5\7C73 \00B7 C40S\68C9\7EB1 \00B7 \7EC7\9020'
    END
WHERE tenant_id = '1';

UPDATE xinlan_comb
SET comb_no = U&'\94A2\7B58-' || lpad(id::text, 3, '0'),
    specification = CASE id
        WHEN 1 THEN U&'2.5\7C73 \00B7 133# \00B7 2\7A7F'
        WHEN 2 THEN U&'2.5\7C73 \00B7 128# \00B7 2\7A7F'
        WHEN 9 THEN U&'2.5\7C73 \00B7 130# \00B7 2\7A7F'
        WHEN 10 THEN U&'2.5\7C73 \00B7 128# \00B7 4\7A7F'
        WHEN 23 THEN U&'2.5\7C73 \00B7 80# \00B7 2\7A7F'
        WHEN 24 THEN U&'2.5\7C73 \00B7 82# \00B7 2\7A7F'
        WHEN 25 THEN U&'2.5\7C73 \00B7 84# \00B7 2\7A7F'
        WHEN 26 THEN U&'2.5\7C73 \00B7 86# \00B7 2\7A7F'
        WHEN 27 THEN U&'2.5\7C73 \00B7 88# \00B7 2\7A7F'
        WHEN 28 THEN U&'2.5\7C73 \00B7 90# \00B7 2\7A7F'
        WHEN 29 THEN U&'2.5\7C73 \00B7 92# \00B7 4\7A7F'
        WHEN 30 THEN U&'2.5\7C73 \00B7 94# \00B7 4\7A7F'
        WHEN 31 THEN U&'2.5\7C73 \00B7 96# \00B7 4\7A7F'
        WHEN 32 THEN U&'2.5\7C73 \00B7 100# \00B7 4\7A7F'
        WHEN 33 THEN U&'2.5\7C73 \00B7 68# \00B7 4\7A7F'
        WHEN 34 THEN U&'2.5\7C73 \00B7 72# \00B7 4\7A7F'
        ELSE specification
    END
WHERE tenant_id = '1';

COMMIT;
