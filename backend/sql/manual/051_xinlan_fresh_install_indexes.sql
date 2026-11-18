-- ============================================================================
-- 051：全新部署补齐现网（192.168.16.188 / 线上）已有的查询索引
--
-- 背景：这几条索引是现网排查慢查询时手工建的，仓库里没有对应脚本，
--       而全新服务器的表由后端 ORM 建表，只会带上主键/唯一约束，
--       因此新库缺这些索引，首屏与排产查询会比现网慢。
-- 用法：全新部署执行一次即可；幂等（IF NOT EXISTS），重复执行无副作用。
--       已有业务库也可安全执行，不会重建同名索引。
-- ============================================================================

-- 系统用户按租户过滤
CREATE INDEX IF NOT EXISTS idx_sys_user_tenant_id
    ON public.sys_user (tenant_id);

-- 链路变更审计：按租户 + 变更类型 + 方案查
CREATE INDEX IF NOT EXISTS idx_xinlan_audit_tenant_type_plan
    ON public.xinlan_schedule_change_audit (tenant_id, change_type, plan_id);

-- 批次按生产订单反查
CREATE INDEX IF NOT EXISTS idx_xinlan_batch_order
    ON public.xinlan_production_batch (tenant_id, production_order_id);

-- 批次按状态 + 齐套时间取数（总览/齐套）
CREATE INDEX IF NOT EXISTS idx_xinlan_batch_status
    ON public.xinlan_production_batch (tenant_id, status, material_ready_at);

-- 排产按状态预筛织轴
CREATE INDEX IF NOT EXISTS idx_xinlan_beam_status
    ON public.xinlan_beam (tenant_id, status, workshop_id);

-- 钢筘可用量按状态取数
CREATE INDEX IF NOT EXISTS idx_xinlan_comb_status
    ON public.xinlan_comb (tenant_id, status, workshop_id);

-- 客户主数据按状态列
CREATE INDEX IF NOT EXISTS idx_xinlan_customer_status
    ON public.xinlan_customer (tenant_id, status);

-- 工序主数据按状态列
CREATE INDEX IF NOT EXISTS idx_xinlan_operation_status
    ON public.xinlan_operation (tenant_id, status);

-- 产品资源映射：生成链路按租户/产品/工序/资源类型取 ACTIVE 映射
CREATE INDEX IF NOT EXISTS idx_xinlan_prm_lookup
    ON public.xinlan_product_resource_mapping
       (tenant_id, product_id, operation_id, resource_type, status);

-- 工序前后关系：按路线取全部关系
CREATE INDEX IF NOT EXISTS idx_xinlan_proc_prec_route
    ON public.xinlan_process_operation_precedence (tenant_id, route_id);

-- 批次按来源方案号反查（拆单写回）
CREATE INDEX IF NOT EXISTS idx_xinlan_production_batch_source_plan
    ON public.xinlan_production_batch (tenant_id, source_plan_no);

-- 工艺路线：按产品 + 状态 + 生效时间取当前版本
CREATE INDEX IF NOT EXISTS idx_xinlan_route_product
    ON public.xinlan_process_route (tenant_id, product_id, status, effective_from);

-- 纱线预占：按物料 + 计划用料时间取数
CREATE INDEX IF NOT EXISTS idx_xinlan_yarn_reservation_material_date
    ON public.xinlan_yarn_reservation (tenant_id, material_id, planned_use_at);
