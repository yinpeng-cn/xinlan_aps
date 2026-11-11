BEGIN;
-- 工厂侧只开放查询与新增：下发不能再改 ERP 行，序号也不能只靠 ERP 现值推。
-- 这张台账记「某个 ERP 行第一次被我们写成时拿到的 GONXUHAOS」，工厂删掉那行后重导仍沿用原号。
CREATE TABLE IF NOT EXISTS public.xinlan_mes_erp_sequence (
 tenant_id varchar(32) NOT NULL, idkey varchar(64) NOT NULL,
 batch_no varchar(64) NOT NULL, stage varchar(32) NOT NULL,
 order_no varchar(64) NOT NULL, item_no varchar(64) NOT NULL,
 gonxuhaos integer NOT NULL CHECK(gonxuhaos>0),
 dispatch_no varchar(64), written_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(tenant_id,idkey)
);
CREATE INDEX IF NOT EXISTS idx_xinlan_mes_erp_sequence_product
 ON public.xinlan_mes_erp_sequence(tenant_id,order_no,item_no,gonxuhaos DESC);
CREATE INDEX IF NOT EXISTS idx_xinlan_mes_erp_sequence_batch
 ON public.xinlan_mes_erp_sequence(tenant_id,batch_no);
COMMIT;
