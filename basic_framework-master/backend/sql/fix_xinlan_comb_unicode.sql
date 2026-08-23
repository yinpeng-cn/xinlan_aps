-- Repair reed labels that were previously saved as literal Unicode escape text.
-- Scope: tenant 1 only. A row-level backup is in sql/backups/.
BEGIN;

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
