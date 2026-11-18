-- 050_xinlan_schedule_generation_indexes.sql
-- 生成排产链路的低风险索引补充。
-- 只增加查询索引，不改变资源选择、试排预占或正式排产硬校验。
-- 必须直接执行本文件，不能包在 BEGIN/COMMIT 中；CONCURRENTLY 避免长时间阻塞业务写入。

\set ON_ERROR_STOP off

-- 任务资源参数：_task_support_resources 按租户、产品、路线和 ACTIVE 状态取最新参数。
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_sched_param_lookup
    ON public.xinlan_product_scheduling_parameter
       (tenant_id, product_id, route_id, status, effective_from DESC, id DESC);

-- 路线工序：生成链路按路线取 ACTIVE 工序并按顺序展开。
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_process_operation_route_active_seq
    ON public.xinlan_process_operation
       (tenant_id, route_id, status, seq_no, id);

-- 产品工序设备映射：设备能力检查按产品、工序和 ACTIVE 状态过滤。
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_product_resource_mapping_lookup
    ON public.xinlan_product_resource_mapping
       (tenant_id, product_id, operation_id, status, resource_type);

-- 系统设置页的 capacity-matrix 按租户、状态和资源类型扫描映射；
-- 原有产品优先索引无法有效支持这个全矩阵查询。
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_resource_mapping_matrix_lookup
    ON public.xinlan_product_resource_mapping
       (tenant_id, status, resource_type, operation_id, product_id, resource_code);

-- 批次与任务的双向关联：生成范围、清理旧 TRIAL 方案和页面回查都会使用。
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_schedule_task_batch_batch
    ON public.xinlan_schedule_task_batch (tenant_id, batch_id, task_id);
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_schedule_task_batch_task
    ON public.xinlan_schedule_task_batch (tenant_id, task_id, batch_id);

-- 当前有效 HELD 预占先按租户/状态/任务关联，再与任务和方案连接，
-- 减少每次候选织轴检查扫描历史 RELEASED 记录的范围。
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_reservation_held_task
    ON public.xinlan_resource_reservation (tenant_id, status, task_id, resource_type, resource_code)
    WHERE status = 'HELD';

-- 纱线库存按物料汇总可用量；部分索引与查询中的有效库存条件保持一致。
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_inventory_available_material
    ON public.xinlan_inventory_lot (tenant_id, material_id)
    WHERE COALESCE(quality_status, 'QUALIFIED') NOT IN ('UNQUALIFIED', '不合格')
      AND COALESCE(status, 'AVAILABLE') IN ('AVAILABLE', 'ACTIVE', '可用', '在库')
      AND COALESCE(source_system, 'WMS') <> 'WMS-PICKED';

-- 工艺卡指定织轴的查询按产品/订单号/最新导入记录取一条。
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_tech_card_beam_lookup
    ON stg.stg_raw_x_zhizaozhizhougongyika
       (upper(trim(item)), upper(trim(po)), etl_ts DESC, id DESC);

-- 新织轴规则按订单产品规格匹配 GUIGE，再取得 ZHIZHOULEI；旧 item/po 索引
-- 对该查询无效，补充规格表达式索引避免工艺卡全表扫描。
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_tech_card_beam_by_spec
    ON stg.stg_raw_x_zhizaozhizhougongyika
       (upper(trim(guige)), etl_ts DESC, id DESC)
    WHERE NULLIF(trim(guige), '') IS NOT NULL
      AND NULLIF(trim(zhizhoulei), '') IS NOT NULL;

-- 订单规格、批次确认和总览的租户范围连接条件。
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_original_order_card_lookup
    ON public.xinlan_original_order
       (tenant_id, order_no, source_detail_key, order_product_no, seq_no, id);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_production_batch_order_lookup
    ON public.xinlan_production_batch (tenant_id, production_order_id, status, id);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_schedule_task_plan_live
    ON public.xinlan_schedule_task (tenant_id, plan_id, status, start_at, sequence_no);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_schedule_audit_chain_lookup
    ON public.xinlan_schedule_change_audit (tenant_id, change_type, plan_id, operated_at DESC);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_purchase_requirement_batch_lookup
    ON public.xinlan_purchase_requirement (tenant_id, batch_id, status);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_inventory_lot_dashboard_lookup
    ON public.xinlan_inventory_lot (tenant_id, material_id, status, source_system);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_transit_stock_material_lookup
    ON public.xinlan_in_transit_stock (tenant_id, material_id, purchase_order_no);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_leftover_yarn_dashboard_lookup
    ON public.xinlan_leftover_yarn_lot (tenant_id, material_id, status, quality_level);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_xinlan_beam_type_available_lookup
    ON public.xinlan_beam (tenant_id, upper(trim(beam_type)), status, current_batch_id, id)
    WHERE current_batch_id IS NULL;

ANALYZE public.xinlan_product_scheduling_parameter;
ANALYZE public.xinlan_process_operation;
ANALYZE public.xinlan_product_resource_mapping;
ANALYZE public.xinlan_schedule_task_batch;
ANALYZE public.xinlan_resource_reservation;
ANALYZE public.xinlan_inventory_lot;
ANALYZE stg.stg_raw_x_zhizaozhizhougongyika;
