BEGIN;
CREATE TABLE IF NOT EXISTS public.xinlan_schedule_unlock_request (
 tenant_id varchar(32) NOT NULL, request_no varchar(64) NOT NULL,
 status varchar(16) NOT NULL DEFAULT 'PENDING', payload jsonb NOT NULL,
 created_by bigint, decided_by bigint,
 created_at timestamptz NOT NULL DEFAULT now(), decided_at timestamptz,
 PRIMARY KEY(tenant_id, request_no)
);
COMMIT;
