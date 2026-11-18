-- ============================================================================
-- 044_xinlan_product_category_batchcode.sql
-- 日期：2026-09-23   环境：192.168.16.188 / xinlan_auxiliary_schedule / public
-- 状态：**已于 2026-09-23 19:15 执行到 public**（加列 + 回填 41 行「牛仔」/171 行 NULL，
--        矩阵 265/367 行有分类；备份表 public.bak_product_category_20260923 212 行；
--        执行记录 工厂数据库\_043_044_exec.txt）。
-- 目的：给产品主数据加「产品分类」列，并用 ERP 的 BATCHCODE 回填，
--       让产能矩阵「产品」列按工厂的产品分类显示，而不是每个订单的货号。
-- ----------------------------------------------------------------------------
-- 源与实测（只读盘点，见 _batchcode_probe.txt）
--   · BATCHCODE 只在 ERPUSER.X_CUSTOMORDERDETAIL（订单明细）有，PG 侧已镜像为
--     stg.stg_raw_x_customorderdetail.batchcode varchar(10)。
--   · 取值：42 行 / 41 品号，**全部是「牛仔」**（本批数据只有一个分类值）。
--   · 同一品号分类唯一（无一品多类）。
--   · 矩阵现有 23 个产品码里，12 个能按 product_code=itemno 拿到「牛仔」，
--     其余 11 个只出现在订单工序表（该表无 BATCHCODE）→ 保持 NULL，页面回落显示货号。
--   · 新产品下达（工厂产品档案）没有 BATCHCODE 列 → 只走档案来源的品号分类为 NULL。
-- 口径：ERP 没有的不补充；分类只是显示口径，product_code 仍是业务主键，
--       回写契约（21 段 product）不设 xcmp —— 本列有 ERP 来源，允许被清洗层刷新。
-- 同步清单（本脚本只覆盖 public 立即可见，其余已在仓库改好，下次跑 99 自动对齐）：
--   02_stg_clean_tables.sql（stg_clean_product 加列）、09_add_missing_columns.sql
--   （public + stg + test 三侧 ADD COLUMN IF NOT EXISTS + COMMENT + 回滚段）、
--   12_clean_master_data.sql（od.batchcode → product_category）、
--   后端 process_route/service.py 矩阵 SQL、前端 p0-foundation.js 产品列。
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 0. 备份（本列是新增列，回滚只需 DROP COLUMN；备份表只为留痕回填前的空态）
-- ----------------------------------------------------------------------------
DROP TABLE IF EXISTS public.bak_product_category_20260923;
CREATE TABLE public.bak_product_category_20260923 AS
SELECT id, tenant_id, product_code, product_name, NULL::varchar(50) AS product_category_old
  FROM public.xinlan_product;
SELECT count(*) AS 备份行数 FROM public.bak_product_category_20260923;   -- 期望 212

-- ----------------------------------------------------------------------------
-- 1. 加列（可空、无默认，秒级；已授权范围）
-- ----------------------------------------------------------------------------
ALTER TABLE public.xinlan_product ADD COLUMN IF NOT EXISTS product_category varchar(50);

COMMENT ON COLUMN public.xinlan_product.product_category IS
    '产品分类（工厂侧口径，如「牛仔」）。源：X_CUSTOMORDERDETAIL.BATCHCODE，按品号取唯一值；'
    'ERP 无该列的品号留 NULL（实库 41 品号有值 / 其余来源无）。产能矩阵「产品」列用它做主行，'
    'product_code 退为副行，避免页面按每个订单的货号展开。';

-- ----------------------------------------------------------------------------
-- 2. 回填（一个事务；第 3 节看过再 COMMIT）
-- ----------------------------------------------------------------------------
BEGIN;

UPDATE public.xinlan_product p
   SET product_category = s.batchcode,
       updated_time     = CURRENT_TIMESTAMP
  FROM (SELECT upper(trim(itemno))        AS code,
               max(nullif(trim(batchcode), '')) AS batchcode
          FROM stg.stg_raw_x_customorderdetail
         WHERE itemno IS NOT NULL AND trim(itemno) <> ''
         GROUP BY 1) s
 WHERE s.code = p.product_code
   AND s.batchcode IS NOT NULL
   AND p.tenant_id = '1'
   AND p.product_category IS DISTINCT FROM s.batchcode;   -- 幂等：同值不重写

-- ----------------------------------------------------------------------------
-- 3. 校验
-- ----------------------------------------------------------------------------
SELECT coalesce(product_category,'(NULL)') AS 分类, count(*) AS 产品数
  FROM public.xinlan_product GROUP BY 1 ORDER BY 2 DESC;
-- 期望：牛仔 41 行 / (NULL) 171 行，合计 212

-- 矩阵 23 个产品码能看到什么（12 个有分类、11 个回落货号）
SELECT pr.product_code, pr.product_category, count(*) AS 映射行数
  FROM public.xinlan_product_resource_mapping m
  JOIN public.xinlan_product pr ON pr.id = m.product_id
 WHERE m.status='ACTIVE' GROUP BY 1,2 ORDER BY 2 NULLS LAST, 1;

-- ----------------------------------------------------------------------------
-- 4. 落库
-- ----------------------------------------------------------------------------
COMMIT;
-- ROLLBACK;

-- ----------------------------------------------------------------------------
-- 5. 回滚
-- ----------------------------------------------------------------------------
-- BEGIN;
-- UPDATE public.xinlan_product p
--    SET product_category = b.product_category_old
--   FROM public.bak_product_category_20260923 b WHERE p.id = b.id;
-- COMMIT;
-- 彻底撤销（本列是本轮新加的，删列即完全回到改前）：
-- ALTER TABLE public.xinlan_product DROP COLUMN IF EXISTS product_category;
-- DROP TABLE IF EXISTS public.bak_product_category_20260923;

-- ----------------------------------------------------------------------------
-- 6. 备注
--   · 后端矩阵接口新增 select product.product_category，改完必须重启后端
--     （dev 热重载不可信），前端只需硬刷新。
--   · 下次跑 99 时，21 段会按 stg_clean_product.product_category 增量刷新这列；
--     本脚本的回填值与 12 段清洗式一致（同取 max(nullif(trim(batchcode),''))），
--     所以跑完不会判出差异。
--   · 若工厂后续在 ERP 里给更多品类赋值，重跑 ETL 即自动铺开，无需再动代码。
-- ============================================================================
