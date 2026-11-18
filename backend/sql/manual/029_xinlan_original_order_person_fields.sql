-- ============================================================================
-- 鑫兰辅助排程 · 029：原始订单接口补"业务员/跟单员"身份字段
-- 目标库：xinlan_auxiliary_schedule
-- 背景：营销侧（拆单方）查询 GET /api/v1/xinlan/sales-orders/original-orders/claim
--       后必须拿到业务员/跟单员编号才肯接收拆单回写；而接口读的
--       public.xinlan_original_order 是从 ERP 明细表 X_CUSTOMORDERDETAIL 建的，
--       人员字段只存在于订单主表 X_CUSTOMORDER，所以之前没带下来。
-- 源：stg.stg_raw_x_customorder（行键 orderno，72 行 orderno 唯一 → join 不翻倍）
--       salesid / salesname                     业务员编号 / 姓名
--       gendanyuanid / gendanyuanname           跟单员编号 / 姓名
-- 说明：接口实现是 SELECT *（无字段白名单），因此加完列即自动返回，后端零改动。
-- 幂等：全部 IF NOT EXISTS / 条件回填，可重跑。
-- 执行：Navicat 或 psql，库 = xinlan_auxiliary_schedule。
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1. 三处结构对齐：public 业务表、test 迁移镜像、stg_clean 清洗层
--    （清洗层缺列会导致每次迁移装载时这 4 列被丢掉）
-- ----------------------------------------------------------------------------
ALTER TABLE public.xinlan_original_order
    ADD COLUMN IF NOT EXISTS salesperson_id   varchar(64),
    ADD COLUMN IF NOT EXISTS salesperson_name varchar(128),
    ADD COLUMN IF NOT EXISTS merchandiser_id   varchar(64),
    ADD COLUMN IF NOT EXISTS merchandiser_name varchar(128);

COMMENT ON COLUMN public.xinlan_original_order.salesperson_id    IS '业务员编号 ← ERP X_CUSTOMORDER.SALESID';
COMMENT ON COLUMN public.xinlan_original_order.salesperson_name  IS '业务员姓名 ← ERP X_CUSTOMORDER.SALESNAME';
COMMENT ON COLUMN public.xinlan_original_order.merchandiser_id   IS '跟单员编号 ← ERP X_CUSTOMORDER.GENDANYUANID';
COMMENT ON COLUMN public.xinlan_original_order.merchandiser_name IS '跟单员姓名 ← ERP X_CUSTOMORDER.GENDANYUANNAME';

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'test' AND table_name = 'xinlan_original_order') THEN
        EXECUTE 'ALTER TABLE test.xinlan_original_order
                     ADD COLUMN IF NOT EXISTS salesperson_id   varchar(64),
                     ADD COLUMN IF NOT EXISTS salesperson_name varchar(128),
                     ADD COLUMN IF NOT EXISTS merchandiser_id   varchar(64),
                     ADD COLUMN IF NOT EXISTS merchandiser_name varchar(128)';
        RAISE NOTICE '[完成] test.xinlan_original_order 已加 4 列';
    ELSE
        RAISE NOTICE '[跳过] test.xinlan_original_order 不存在';
    END IF;

    IF EXISTS (SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'stg' AND table_name = 'stg_clean_original_order') THEN
        EXECUTE 'ALTER TABLE stg.stg_clean_original_order
                     ADD COLUMN IF NOT EXISTS salesperson_id   varchar(64),
                     ADD COLUMN IF NOT EXISTS salesperson_name varchar(128),
                     ADD COLUMN IF NOT EXISTS merchandiser_id   varchar(64),
                     ADD COLUMN IF NOT EXISTS merchandiser_name varchar(128)';
        RAISE NOTICE '[完成] stg.stg_clean_original_order 已加 4 列';
    ELSE
        RAISE NOTICE '[跳过] stg.stg_clean_original_order 不存在';
    END IF;
END $$;

-- ----------------------------------------------------------------------------
-- 2. 存量回填：按订单号从主表镜像带下来
--    只补空值，不覆盖已有值；源表里订单号不存在或本身为空的行保持 NULL。
-- ----------------------------------------------------------------------------
WITH src AS (
    SELECT h.orderno,
           NULLIF(trim(h.salesid), '')       AS salesperson_id,
           NULLIF(trim(h.salesname), '')     AS salesperson_name,
           NULLIF(trim(h.gendanyuanid), '')  AS merchandiser_id,
           NULLIF(trim(h.gendanyuanname), '') AS merchandiser_name
    FROM stg.stg_raw_x_customorder h
)
UPDATE public.xinlan_original_order o
SET salesperson_id    = COALESCE(o.salesperson_id,    src.salesperson_id),
    salesperson_name  = COALESCE(o.salesperson_name,  src.salesperson_name),
    merchandiser_id   = COALESCE(o.merchandiser_id,   src.merchandiser_id),
    merchandiser_name = COALESCE(o.merchandiser_name, src.merchandiser_name),
    updated_time      = CURRENT_TIMESTAMP
FROM src
WHERE src.orderno = o.order_no
  AND (o.salesperson_id IS NULL OR o.merchandiser_id IS NULL);

-- ----------------------------------------------------------------------------
-- 3. 校验（只读）：接口返回覆盖率应与 ERP 主表一致
-- ----------------------------------------------------------------------------
-- SELECT count(*) AS 总行数,
--        count(salesperson_id)  AS 有业务员编号,
--        count(merchandiser_id) AS 有跟单员编号
-- FROM public.xinlan_original_order;
-- SELECT order_no, salesperson_id, salesperson_name, merchandiser_id, merchandiser_name
-- FROM public.xinlan_original_order ORDER BY id LIMIT 5;
