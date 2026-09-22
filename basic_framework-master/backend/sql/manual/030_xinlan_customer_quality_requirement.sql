-- ============================================================================
-- 鑫兰辅助排程 · 030：客户主数据补「特殊质量要求」列
-- 目标库：xinlan_auxiliary_schedule
-- 背景：客户主数据页需要维护「特殊质量要求」并落库保留。
--       Oracle 侧无客户级质量字段（X_CUSTOMORDER 只有订单级 DYEREQUIRE /
--       WEAVEREQUIRE / FINISHREQUIRE 等），该列口径为人工维护，不参与迁移装载，
--       整批迁移重跑不会写入它，但 public_reset_before_real_load.sql 全量重置时会一并清掉。
-- 状态列：status 已有（varchar(16) NOT NULL），本次仅放开接口修改（生效 ACTIVE / 停用 INACTIVE）。
-- 说明：接口读 ORM 模型，加列 + 同步 CustomerModel / schema 即生效。
-- 幂等：IF NOT EXISTS，可重跑。
-- 执行：Navicat 或 psql，库 = xinlan_auxiliary_schedule。
-- ============================================================================

ALTER TABLE public.xinlan_customer
    ADD COLUMN IF NOT EXISTS quality_requirement varchar(500);

COMMENT ON COLUMN public.xinlan_customer.quality_requirement
    IS '特殊质量要求（客户主数据页人工维护，Oracle 无来源）';
