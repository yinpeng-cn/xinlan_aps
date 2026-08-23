-- Snapshot before correcting incorrectly stored PostgreSQL Unicode escape text.
-- Restore only comb_no and specification if a rollback is required.
BEGIN;
UPDATE xinlan_comb SET comb_no = '\94A2\7B58-001', specification = '2.5\7C73 \00B7 133# \00B7 2\7A7F' WHERE id = 1 AND tenant_id = '1';
UPDATE xinlan_comb SET comb_no = '\94A2\7B58-002', specification = '2.5\7C73 \00B7 128# \00B7 2\7A7F' WHERE id = 2 AND tenant_id = '1';
UPDATE xinlan_comb SET comb_no = '\94A2\7B58-009', specification = '2.5\7C73 \00B7 130# \00B7 2\7A7F' WHERE id = 9 AND tenant_id = '1';
UPDATE xinlan_comb SET comb_no = '\94A2\7B58-010', specification = '2.5\7C73 \00B7 128# \00B7 4\7A7F' WHERE id = 10 AND tenant_id = '1';
UPDATE xinlan_comb SET comb_no = '\94A2\7B58-023', specification = '2.5\7C73 \00B7 80# \00B7 2\7A7F' WHERE id = 23 AND tenant_id = '1';
UPDATE xinlan_comb SET comb_no = '\94A2\7B58-024', specification = '2.5\7C73 \00B7 82# \00B7 2\7A7F' WHERE id = 24 AND tenant_id = '1';
UPDATE xinlan_comb SET comb_no = '\94A2\7B58-025', specification = '2.5\7C73 \00B7 84# \00B7 2\7A7F' WHERE id = 25 AND tenant_id = '1';
UPDATE xinlan_comb SET comb_no = '\94A2\7B58-026', specification = '2.5\7C73 \00B7 86# \00B7 2\7A7F' WHERE id = 26 AND tenant_id = '1';
UPDATE xinlan_comb SET comb_no = '\94A2\7B58-027', specification = '2.5\7C73 \00B7 88# \00B7 2\7A7F' WHERE id = 27 AND tenant_id = '1';
UPDATE xinlan_comb SET comb_no = '\94A2\7B58-028', specification = '2.5\7C73 \00B7 90# \00B7 2\7A7F' WHERE id = 28 AND tenant_id = '1';
UPDATE xinlan_comb SET comb_no = '\94A2\7B58-029', specification = '2.5\7C73 \00B7 92# \00B7 4\7A7F' WHERE id = 29 AND tenant_id = '1';
UPDATE xinlan_comb SET comb_no = '\94A2\7B58-030', specification = '2.5\7C73 \00B7 94# \00B7 4\7A7F' WHERE id = 30 AND tenant_id = '1';
UPDATE xinlan_comb SET comb_no = '\94A2\7B58-031', specification = '2.5\7C73 \00B7 96# \00B7 4\7A7F' WHERE id = 31 AND tenant_id = '1';
UPDATE xinlan_comb SET comb_no = '\94A2\7B58-032', specification = '2.5\7C73 \00B7 100# \00B7 4\7A7F' WHERE id = 32 AND tenant_id = '1';
UPDATE xinlan_comb SET comb_no = '\94A2\7B58-033', specification = '2.5\7C73 \00B7 68# \00B7 4\7A7F' WHERE id = 33 AND tenant_id = '1';
UPDATE xinlan_comb SET comb_no = '\94A2\7B58-034', specification = '2.5\7C73 \00B7 72# \00B7 4\7A7F' WHERE id = 34 AND tenant_id = '1';
COMMIT;
