-- Snapshot before repairing literal PostgreSQL Unicode escape text.
-- Restore only beam_type and specification if a rollback is required.
BEGIN;
UPDATE xinlan_beam SET beam_type = '\7EC7\8F74-001', specification = '2.3\7C73 \00B7 40S\68C9\7EB1 \00B7 \7EC7\9020' WHERE id = 1 AND tenant_id = '1';
UPDATE xinlan_beam SET beam_type = '\7EC7\8F74-002', specification = '2.3\7C73 \00B7 40S\68C9\7EB1 \00B7 \7EC7\9020' WHERE id = 2 AND tenant_id = '1';
UPDATE xinlan_beam SET beam_type = '\7EC7\8F74-003', specification = '2.3\7C73 \00B7 40S\68C9\7EB1 \00B7 \7EC7\9020' WHERE id = 3 AND tenant_id = '1';
UPDATE xinlan_beam SET beam_type = '\7EC7\8F74-004', specification = '2.5\7C73 \00B7 32S\68C9\7EB1 \00B7 \7EC7\9020' WHERE id = 10 AND tenant_id = '1';
UPDATE xinlan_beam SET beam_type = '\7EC7\8F74-005', specification = '2.5\7C73 \00B7 32S\68C9\7EB1 \00B7 \7EC7\9020' WHERE id = 11 AND tenant_id = '1';
UPDATE xinlan_beam SET beam_type = '\7EC7\8F74-006', specification = '2.5\7C73 \00B7 C40S\68C9\7EB1 \00B7 \7EC7\9020' WHERE id = 24 AND tenant_id = '1';
UPDATE xinlan_beam SET beam_type = '\7EC7\8F74-007', specification = '2.5\7C73 \00B7 C40S\68C9\7EB1 \00B7 \7EC7\9020' WHERE id = 25 AND tenant_id = '1';
UPDATE xinlan_beam SET beam_type = '\7EC7\8F74-008', specification = '2.5\7C73 \00B7 C40S\68C9\7EB1 \00B7 \7EC7\9020' WHERE id = 26 AND tenant_id = '1';
UPDATE xinlan_beam SET beam_type = '\7EC7\8F74-009', specification = '2.5\7C73 \00B7 C40S\68C9\7EB1 \00B7 \7EC7\9020' WHERE id = 27 AND tenant_id = '1';
UPDATE xinlan_beam SET beam_type = '\7EC7\8F74-010', specification = '2.5\7C73 \00B7 C40S\68C9\7EB1 \00B7 \7EC7\9020' WHERE id = 28 AND tenant_id = '1';
UPDATE xinlan_beam SET beam_type = '\7EC7\8F74-011', specification = '2.5\7C73 \00B7 C40S\68C9\7EB1 \00B7 \7EC7\9020' WHERE id = 29 AND tenant_id = '1';
UPDATE xinlan_beam SET beam_type = '\7EC7\8F74-012', specification = '2.5\7C73 \00B7 C40S\68C9\7EB1 \00B7 \7EC7\9020' WHERE id = 30 AND tenant_id = '1';
UPDATE xinlan_beam SET beam_type = '\7EC7\8F74-013', specification = '2.5\7C73 \00B7 C40S\68C9\7EB1 \00B7 \7EC7\9020' WHERE id = 31 AND tenant_id = '1';
UPDATE xinlan_beam SET beam_type = '\7EC7\8F74-014', specification = '2.5\7C73 \00B7 C40S\68C9\7EB1 \00B7 \7EC7\9020' WHERE id = 32 AND tenant_id = '1';
UPDATE xinlan_beam SET beam_type = '\7EC7\8F74-015', specification = '2.5\7C73 \00B7 C40S\68C9\7EB1 \00B7 \7EC7\9020' WHERE id = 33 AND tenant_id = '1';
UPDATE xinlan_beam SET beam_type = '\7EC7\8F74-016', specification = '2.5\7C73 \00B7 C40S\68C9\7EB1 \00B7 \7EC7\9020' WHERE id = 34 AND tenant_id = '1';
UPDATE xinlan_beam SET beam_type = '\7EC7\8F74-017', specification = '2.5\7C73 \00B7 C40S\68C9\7EB1 \00B7 \7EC7\9020' WHERE id = 35 AND tenant_id = '1';
COMMIT;
