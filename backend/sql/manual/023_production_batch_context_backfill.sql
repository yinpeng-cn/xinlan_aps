-- Backfill display context for the production-batch confirmation page.
-- Scope: local development tenant only.  This script does not change existing
-- production orders, batch quantities, routes, resource mappings, or schedule tasks.
-- Existing manually maintained bindings and parameters are retained.

BEGIN;

-- Sales orders do not have a separate salesperson master in this development
-- database.  Fill only blank display fields for orders that actually feed a
-- production order; existing values, including MO-202608-002, stay untouched.
UPDATE public.xinlan_sales_order so
SET
  salesperson_name = COALESCE(
    so.salesperson_name,
    (ARRAY['张敏', '王磊', '刘芳', '周强', '陈莉'])[1 + MOD(so.id - 1, 5)]
  ),
  delivery_mode = COALESCE(
    so.delivery_mode,
    (ARRAY['客户自提', '物流配送', '送货上门'])[1 + MOD(so.id - 1, 3)]
  ),
  updated_time = CURRENT_TIMESTAMP
WHERE so.tenant_id = '1'
  AND EXISTS (
    SELECT 1
    FROM public.xinlan_production_order po
    JOIN public.xinlan_sales_order_line sol
      ON sol.tenant_id = po.tenant_id AND sol.id = po.sales_order_line_id
    WHERE po.tenant_id = so.tenant_id AND sol.sales_order_id = so.id
  )
  AND (so.salesperson_name IS NULL OR so.delivery_mode IS NULL);

-- Bind each production order to the route already used by its own batches.
-- The unique constraint means this is safe to run repeatedly and never
-- replaces a technician-maintained binding.
INSERT INTO public.xinlan_production_order_process_binding (
  tenant_id, tenant_name, production_order_id, route_id, route_version,
  technical_owner_name, bound_at, status, remark, created_time, updated_time, version
)
SELECT
  po.tenant_id,
  po.tenant_name,
  po.id,
  batch.route_id,
  route.route_version,
  (ARRAY['李工', '王工', '赵工', '孙工', '周工'])[1 + MOD(po.id - 1, 5)],
  COALESCE(po.confirmed_at, po.created_time, CURRENT_TIMESTAMP),
  'ACTIVE',
  '本地模拟工艺绑定：按生产订单现有批次路线自动补齐，用于生产批次确认页面展示。',
  CURRENT_TIMESTAMP,
  CURRENT_TIMESTAMP,
  1
FROM public.xinlan_production_order po
JOIN LATERAL (
  SELECT b.route_id
  FROM public.xinlan_production_batch b
  WHERE b.tenant_id = po.tenant_id AND b.production_order_id = po.id
  ORDER BY b.id
  LIMIT 1
) batch ON TRUE
JOIN public.xinlan_process_route route
  ON route.tenant_id = po.tenant_id AND route.id = batch.route_id
WHERE po.tenant_id = '1'
ON CONFLICT (tenant_id, production_order_id) DO NOTHING;

-- Fill the scheduling card at the product-and-route level.  BOM materials,
-- beams and reeds are selected from existing local master data.  This creates
-- no new master data and leaves any existing product-route parameter intact.
WITH order_route AS (
  SELECT DISTINCT ON (po.tenant_id, sol.product_id, b.route_id)
    po.tenant_id,
    po.tenant_name,
    sol.product_id,
    b.route_id,
    p.specification,
    route.route_code
  FROM public.xinlan_production_order po
  JOIN public.xinlan_sales_order_line sol
    ON sol.tenant_id = po.tenant_id AND sol.id = po.sales_order_line_id
  JOIN public.xinlan_product p
    ON p.tenant_id = sol.tenant_id AND p.id = sol.product_id
  JOIN public.xinlan_production_batch b
    ON b.tenant_id = po.tenant_id AND b.production_order_id = po.id
  JOIN public.xinlan_process_route route
    ON route.tenant_id = b.tenant_id AND route.id = b.route_id
  WHERE po.tenant_id = '1'
  ORDER BY po.tenant_id, sol.product_id, b.route_id, po.id, b.id
)
INSERT INTO public.xinlan_product_scheduling_parameter (
  tenant_id, tenant_name, product_id, route_id, warp_material_id, weft_material_id,
  warp_density, weft_density, dye_mode, color_standard, beam_id, comb_id,
  preferred_loom_type, preparation_minutes, quality_requirement, remark,
  status, effective_from, created_time, updated_time, version
)
SELECT
  item.tenant_id,
  item.tenant_name,
  item.product_id,
  item.route_id,
  COALESCE(bom.warp_material_id, fallback.warp_material_id),
  COALESCE(bom.weft_material_id, fallback.weft_material_id, bom.warp_material_id),
  CASE
    WHEN item.specification ILIKE '%200%100%' THEN '200 根/英寸'
    WHEN item.specification ILIKE '%150%80%' THEN '150 根/英寸'
    WHEN item.specification ILIKE '%133%72%' THEN '133 根/英寸'
    WHEN item.specification ILIKE '%130%70%' THEN '130 根/英寸'
    WHEN item.specification ILIKE '%128%68%' THEN '128 根/英寸'
    WHEN item.specification ILIKE '%120%80%' THEN '120 根/英寸'
    WHEN item.specification ILIKE '%110%76%' THEN '110 根/英寸'
    WHEN item.specification ILIKE '%110%70%' THEN '110 根/英寸'
    ELSE '按工艺卡确认'
  END,
  CASE
    WHEN item.specification ILIKE '%200%100%' THEN '100 根/英寸'
    WHEN item.specification ILIKE '%150%80%' THEN '80 根/英寸'
    WHEN item.specification ILIKE '%133%72%' THEN '72 根/英寸'
    WHEN item.specification ILIKE '%130%70%' THEN '70 根/英寸'
    WHEN item.specification ILIKE '%128%68%' THEN '68 根/英寸'
    WHEN item.specification ILIKE '%120%80%' THEN '80 根/英寸'
    WHEN item.specification ILIKE '%110%76%' THEN '76 根/英寸'
    WHEN item.specification ILIKE '%110%70%' THEN '70 根/英寸'
    ELSE '按工艺卡确认'
  END,
  CASE WHEN item.route_code LIKE 'ROUTE-%' THEN '活性染色' ELSE '按工艺卡确认' END,
  COALESCE(NULLIF(item.specification, ''), '首件色样确认'),
  beam.id,
  comb.id,
  COALESCE(resource.loom_type, '喷气织机'),
  30 + MOD(item.product_id * 5, 31),
  '色差、门幅和克重按首件确认；生产前复核工艺卡、纱线批次和设备可用时窗。',
  '本地模拟排产参数：依据现有产品、路线、BOM和资源主数据补齐，用于生产批次确认页面展示。',
  'ACTIVE',
  CURRENT_DATE,
  CURRENT_TIMESTAMP,
  CURRENT_TIMESTAMP,
  1
FROM order_route item
LEFT JOIN LATERAL (
  SELECT
    MIN(bi.material_id) FILTER (WHERE bi.id_rank = 1) AS warp_material_id,
    MIN(bi.material_id) FILTER (WHERE bi.id_rank = 2) AS weft_material_id
  FROM (
    SELECT material_id, ROW_NUMBER() OVER (ORDER BY id) AS id_rank
    FROM public.xinlan_bom_item
    WHERE tenant_id = item.tenant_id AND product_id = item.product_id
  ) bi
) bom ON TRUE
LEFT JOIN LATERAL (
  SELECT
    MIN(id) AS warp_material_id,
    MIN(id) FILTER (WHERE id > (SELECT MIN(id) FROM public.xinlan_material WHERE tenant_id = item.tenant_id))
      AS weft_material_id
  FROM public.xinlan_material
  WHERE tenant_id = item.tenant_id
) fallback ON TRUE
LEFT JOIN LATERAL (
  SELECT id
  FROM public.xinlan_beam
  WHERE tenant_id = item.tenant_id
  ORDER BY id
  OFFSET MOD(item.product_id, 3)
  LIMIT 1
) beam ON TRUE
LEFT JOIN LATERAL (
  SELECT id
  FROM public.xinlan_comb
  WHERE tenant_id = item.tenant_id
  ORDER BY id
  OFFSET MOD(item.product_id, 3)
  LIMIT 1
) comb ON TRUE
LEFT JOIN LATERAL (
  SELECT machine.machine_type AS loom_type
  FROM public.xinlan_product_resource_mapping mapping
  JOIN public.xinlan_machine machine
    ON machine.tenant_id = mapping.tenant_id AND machine.machine_code = mapping.resource_code
  WHERE mapping.tenant_id = item.tenant_id
    AND mapping.product_id = item.product_id
    AND mapping.status = 'ACTIVE'
    AND (machine.machine_type ILIKE '%织%' OR machine.machine_name ILIKE '%织%')
  ORDER BY mapping.id
  LIMIT 1
) resource ON TRUE
ON CONFLICT (tenant_id, product_id, route_id) DO NOTHING;

COMMIT;

-- Post-run verification:
-- SELECT COUNT(*) FROM public.xinlan_production_order_process_binding
-- WHERE tenant_id = '1' AND status = 'ACTIVE';
