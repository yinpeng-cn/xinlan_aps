-- Give the existing process routes distinct, readable mock combinations.
-- This keeps route IDs and operation-row IDs unchanged; only operation links
-- and demonstration parameters are adjusted for tenant 1.
BEGIN;

WITH route_steps(route_code, seq_no, operation_id) AS (
    VALUES
        ('ROUTE-001', 1, 13), ('ROUTE-001', 2, 14), ('ROUTE-001', 3, 15),
        ('ROUTE-002', 1, 13), ('ROUTE-002', 2,  1), ('ROUTE-002', 3, 15),
        ('ROUTE-003', 1, 13), ('ROUTE-003', 2,  2), ('ROUTE-003', 3, 15),
        ('ROUTE-004', 1, 13), ('ROUTE-004', 2,  3), ('ROUTE-004', 3, 15),
        ('ROUTE-005', 1, 13), ('ROUTE-005', 2,  1), ('ROUTE-005', 3, 14),
        ('ROUTE-006', 1, 13), ('ROUTE-006', 2,  2), ('ROUTE-006', 3, 14),
        ('ROUTE-007', 1, 13), ('ROUTE-007', 2,  3), ('ROUTE-007', 3, 14),
        ('ROUTE-008', 1, 13), ('ROUTE-008', 2,  1), ('ROUTE-008', 3,  2),
        ('ROUTE-009', 1, 13), ('ROUTE-009', 2,  1), ('ROUTE-009', 3,  3),
        ('ROUTE-010', 1, 13), ('ROUTE-010', 2,  2), ('ROUTE-010', 3,  3),
        ('ROUTE-011', 1, 13), ('ROUTE-011', 2,  1), ('ROUTE-011', 3, 14),
        ('ROUTE-012', 1, 13), ('ROUTE-012', 2,  2), ('ROUTE-012', 3, 15)
)
UPDATE xinlan_process_operation po
SET operation_id = rs.operation_id,
    standard_qty = 80 + mod(r.id - 27, 5) * 20,
    standard_minutes = CASE rs.operation_id
        WHEN 1 THEN 120
        WHEN 2 THEN 95
        WHEN 3 THEN 80
        WHEN 13 THEN 55
        WHEN 14 THEN 70
        WHEN 15 THEN 35
        ELSE po.standard_minutes
    END,
    setup_minutes = CASE rs.operation_id
        WHEN 1 THEN 45
        WHEN 2 THEN 40
        WHEN 3 THEN 35
        ELSE 30
    END,
    changeover_minutes = CASE rs.operation_id
        WHEN 1 THEN 25
        WHEN 2 THEN 20
        WHEN 3 THEN 20
        ELSE 15
    END,
    min_transfer_minutes = CASE rs.operation_id
        WHEN 1 THEN 60
        WHEN 2 THEN 45
        WHEN 3 THEN 30
        WHEN 13 THEN 30
        WHEN 14 THEN 45
        WHEN 15 THEN 0
        ELSE po.min_transfer_minutes
    END,
    updated_time = now()
FROM xinlan_process_route r, route_steps rs
WHERE po.route_id = r.id
  AND rs.route_code = r.route_code
  AND rs.seq_no = po.seq_no
  AND po.tenant_id = '1'
  AND r.tenant_id = '1'
  AND r.status = 'ACTIVE';

COMMIT;
