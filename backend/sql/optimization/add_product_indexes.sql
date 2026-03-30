-- =============================================
-- 产品查询性能优化 - 索引创建脚本
-- 创建时间: 2026-02-02
-- 说明: 为 tdm_rec_product 表添加索引以优化查询性能
-- =============================================

-- 1. 产品编码索引（精确查询，高频使用）
CREATE INDEX IF NOT EXISTS idx_product_c_pd_id 
ON tdm_rec_product(c_pd_id);

-- 2. 组织结构索引（模糊查询优化，支持前缀匹配）
CREATE INDEX IF NOT EXISTS idx_product_weav_structure 
ON tdm_rec_product(c_weav_structure);

-- 3. 克重索引（范围查询优化）
CREATE INDEX IF NOT EXISTS idx_product_weight 
ON tdm_rec_product(n_weight);

-- 4. 成分字段复合索引（用于成分百分比精确匹配）
CREATE INDEX IF NOT EXISTS idx_product_cotton 
ON tdm_rec_product(c_cotton, n_cotton_cnt) 
WHERE c_cotton IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_product_polyster 
ON tdm_rec_product(c_polyster, n_polyster_cnt) 
WHERE c_polyster IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_product_spandex 
ON tdm_rec_product(c_spandex, n_spandex_cnt) 
WHERE c_spandex IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_product_rayon 
ON tdm_rec_product(c_rayon, n_rayon_cnt) 
WHERE c_rayon IS NOT NULL;

-- 5. 常用筛选字段索引
CREATE INDEX IF NOT EXISTS idx_product_warp_met_1 
ON tdm_rec_product(c_warp_met_1);

CREATE INDEX IF NOT EXISTS idx_product_weft_met_1 
ON tdm_rec_product(c_weft_met_1);

CREATE INDEX IF NOT EXISTS idx_product_fabric_style 
ON tdm_rec_product(c_fabric_style);

-- 6. 私有状态索引（用于过滤私有产品）
CREATE INDEX IF NOT EXISTS idx_product_siyou_status 
ON tdm_rec_product(n_siyou_status);

-- 7. 主键排序优化（降序查询优化）
-- PostgreSQL 会自动为主键创建索引，但可以创建降序索引优化 ORDER BY id DESC
CREATE INDEX IF NOT EXISTS idx_product_id_desc 
ON tdm_rec_product(id DESC);

-- =============================================
-- 客户查询性能优化 - 索引创建脚本
-- =============================================

-- 1. 客户名称索引（支持模糊查询，使用 GIN 索引和 pg_trgm 扩展）
-- 需要先启用 pg_trgm 扩展
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- 为客户名称创建 GIN 索引（模糊查询优化）
CREATE INDEX IF NOT EXISTS idx_customer_name_gin 
ON tdm_rec_customer USING gin(n_name gin_trgm_ops);

-- 2. 地区路径索引（支持模糊查询）
CREATE INDEX IF NOT EXISTS idx_customer_country_area_gin 
ON tdm_rec_customer USING gin(n_country_area gin_trgm_ops);

-- 3. 如果不想使用 GIN 索引，可以使用普通 B-Tree 索引（前缀匹配性能较好）
-- CREATE INDEX IF NOT EXISTS idx_customer_name_btree 
-- ON tdm_rec_customer(n_name);
-- 
-- CREATE INDEX IF NOT EXISTS idx_customer_country_area_btree 
-- ON tdm_rec_customer(n_country_area);

-- =============================================
-- 查看索引创建情况
-- =============================================
-- SELECT schemaname, tablename, indexname, indexdef 
-- FROM pg_indexes 
-- WHERE tablename IN ('tdm_rec_product', 'tdm_rec_customer')
-- ORDER BY tablename, indexname;

-- =============================================
-- 性能分析查询示例
-- =============================================
-- EXPLAIN ANALYZE 
-- SELECT * FROM tdm_rec_product 
-- WHERE c_pd_id = 'PROD001';
-- 
-- EXPLAIN ANALYZE 
-- SELECT * FROM tdm_rec_product 
-- WHERE c_weav_structure ILIKE '%斜纹%';
-- 
-- EXPLAIN ANALYZE 
-- SELECT * FROM tdm_rec_product 
-- WHERE n_weight BETWEEN 100 AND 200;
