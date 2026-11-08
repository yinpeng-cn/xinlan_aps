-- Repair literal Unicode escape text in the beam management data.
-- Scope: tenant 1 only. The separate backup file preserves the current values.
BEGIN;

UPDATE xinlan_beam
SET beam_type = U&'\7EC7\8F74-' || right(beam_code, 3),
    specification = CASE
        WHEN beam_code IN ('BEAM-001', 'BEAM-002', 'BEAM-003')
            THEN U&'2.3\7C73 \00B7 40S\68C9\7EB1 \00B7 \7EC7\9020'
        WHEN beam_code IN ('BEAM-004', 'BEAM-005')
            THEN U&'2.5\7C73 \00B7 32S\68C9\7EB1 \00B7 \7EC7\9020'
        ELSE U&'2.5\7C73 \00B7 C40S\68C9\7EB1 \00B7 \7EC7\9020'
    END,
    updated_time = now()
WHERE tenant_id = '1';

COMMIT;
