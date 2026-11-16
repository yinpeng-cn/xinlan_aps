-- ============================================================================
-- 鑫兰辅助排程 · 036：产品-设备能力映射补「数据来源」列
-- 目标库：xinlan_auxiliary_schedule
-- 背景：系统设置页「产品 × 设备产能矩阵」的「来源」列此前由前端写死一句
--       PG 表名说明。改为人工维护的数据来源说明（如「近90天MES报工均值」），
--       与标准/实际产能同一套维护入口。
-- 口径：Oracle 侧无任何产能/来源字段，本列纯属项目自维护；整批迁移重跑不会写入它，
--       因此装载脚本 21_load_public.sql 已把 source 加入 xcmp（排除比对），
--       回写时保留 public 现值，不会被清洗层的 NULL 覆盖。
-- 双表：public.xinlan_product_resource_mapping 与 stg.stg_clean_product_resource_mapping
--       必须同时加列 —— 装载器 21 段对「两侧列集合不一致」的表整表跳过（COLUMN_MISMATCH）。
-- 幂等：IF NOT EXISTS，可重跑。
-- 执行：Navicat 或 psql，库 = xinlan_auxiliary_schedule。
-- ============================================================================

ALTER TABLE public.xinlan_product_resource_mapping
    ADD COLUMN IF NOT EXISTS source varchar(255);

COMMENT ON COLUMN public.xinlan_product_resource_mapping.source
    IS '数据来源说明（页面人工维护，Oracle 无来源；装载回写排除比对）';

ALTER TABLE stg.stg_clean_product_resource_mapping
    ADD COLUMN IF NOT EXISTS source varchar(255);

COMMENT ON COLUMN stg.stg_clean_product_resource_mapping.source
    IS '数据来源说明（清洗层不生成，仅为与 public 列集合对齐而存在）';

-- ----------------------------------------------------------------------------
-- 回滚（需要时手工执行；删列会连带丢弃页面已维护的来源文本）
-- ----------------------------------------------------------------------------
-- ALTER TABLE public.xinlan_product_resource_mapping DROP COLUMN IF EXISTS source;
-- ALTER TABLE stg.stg_clean_product_resource_mapping DROP COLUMN IF EXISTS source;
