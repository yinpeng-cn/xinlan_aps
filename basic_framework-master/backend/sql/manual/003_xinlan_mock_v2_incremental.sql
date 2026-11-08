-- Xinlan APS 增量模拟数据
-- 用途：在不删除现有数据的前提下，补充一套可供接口联调的完整业务链路。
-- 特点：所有编号带有 MOCK-V2，重复执行不会重复插入。
-- 注意：仅适合本地开发库，不要在生产库执行。

BEGIN;

-- 所有新增记录使用当前租户；不新增客户，避免影响已有的 3 个客户。
-- tenant_name 从当前租户已有客户读取，避免不同表出现不一致的租户名称。

INSERT INTO public.xinlan_workshop
  (tenant_id, tenant_name, workshop_code, workshop_name, workshop_type, status)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       'MOCK-WEAVE', '模拟织造车间', 'WEAVING', 'ACTIVE'
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_workshop WHERE tenant_id = '1' AND workshop_code = 'MOCK-WEAVE'
);

INSERT INTO public.xinlan_workshop
  (tenant_id, tenant_name, workshop_code, workshop_name, workshop_type, status)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       'MOCK-DYE', '模拟染整车间', 'DYEING', 'ACTIVE'
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_workshop WHERE tenant_id = '1' AND workshop_code = 'MOCK-DYE'
);

INSERT INTO public.xinlan_material
  (tenant_id, tenant_name, material_code, material_name, material_type, specification,
   quantity_unit, status, source_system, source_version)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.code, v.name, v.kind, v.spec, v.unit, 'ACTIVE', 'MOCK', 'MOCK-V2'
FROM (VALUES
  ('MOCK-YARN-C32', '模拟 C32 棉纱', 'YARN', '32S/1', 'KG'),
  ('MOCK-DYE-BLUE', '模拟深蓝染料', 'DYE', '活性染料', 'KG'),
  ('MOCK-DYE-GRAY', '模拟灰色染料', 'DYE', '活性染料', 'KG'),
  ('MOCK-PACK-ROLL', '模拟卷布包装膜', 'PACKING', '标准卷膜', 'ROLL')
) AS v(code, name, kind, spec, unit)
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_material m
  WHERE m.tenant_id = '1' AND m.material_code = v.code
);

INSERT INTO public.xinlan_product
  (tenant_id, tenant_name, product_code, product_name, specification, default_color,
   color_family, dye_type, standard_width, width_unit, quantity_unit, status,
   source_system, source_version)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.code, v.name, v.spec, v.color, v.family, 'REACTIVE', 250, 'CM', 'M',
       'ACTIVE', 'MOCK', 'MOCK-V2'
FROM (VALUES
  ('MOCK-FABRIC-BLUE', '模拟纯棉深蓝布', '32S*32S / 130*70', 'BLUE', 'BLUE'),
  ('MOCK-FABRIC-GRAY', '模拟纯棉灰色布', '32S*32S / 130*70', 'GRAY', 'GRAY')
) AS v(code, name, spec, color, family)
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_product p
  WHERE p.tenant_id = '1' AND p.product_code = v.code
);

INSERT INTO public.xinlan_operation
  (tenant_id, tenant_name, operation_code, operation_name, operation_category, status, description)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.code, v.name, 'PRODUCTION', 'ACTIVE', v.description
FROM (VALUES
  ('MOCK-WEAVING', '模拟织造', '完成模拟坯布织造'),
  ('MOCK-DYEING', '模拟染色', '完成模拟布匹染色'),
  ('MOCK-FINISHING', '模拟后整理', '完成模拟定型和检验')
) AS v(code, name, description)
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_operation o
  WHERE o.tenant_id = '1' AND o.operation_code = v.code
);

INSERT INTO public.xinlan_machine
  (tenant_id, tenant_name, machine_code, machine_name, workshop_id, production_line_code,
   machine_type, machine_model, batch_capacity, capacity_unit, min_width, max_width,
   priority_no, status, source_system, source_version)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.code, v.name, w.id, v.line_code, v.kind, v.model, v.capacity, 'M/H',
       v.min_width, v.max_width, v.priority_no, v.status, 'MOCK', 'MOCK-V2'
FROM (VALUES
  ('MOCK-WEAVE-01', '模拟喷气织机 01', 'MOCK-WEAVE-L1', 'WEAVING', 'MOCK-ZA900', 120::numeric, 180::numeric, 280::numeric, 10, 'AVAILABLE'),
  ('MOCK-WEAVE-02', '模拟喷气织机 02', 'MOCK-WEAVE-L1', 'WEAVING', 'MOCK-ZA900', 110::numeric, 180::numeric, 280::numeric, 11, 'AVAILABLE'),
  ('MOCK-DYE-01', '模拟溢流染色机 01', 'MOCK-DYE-L1', 'DYEING', 'MOCK-HT150', 150::numeric, NULL::numeric, NULL::numeric, 20, 'AVAILABLE')
) AS v(code, name, line_code, kind, model, capacity, min_width, max_width, priority_no, status)
JOIN public.xinlan_workshop w ON w.tenant_id = '1' AND w.workshop_code =
  CASE WHEN v.kind = 'WEAVING' THEN 'MOCK-WEAVE' ELSE 'MOCK-DYE' END
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_machine m
  WHERE m.tenant_id = '1' AND m.machine_code = v.code
);

INSERT INTO public.xinlan_beam
  (tenant_id, tenant_name, beam_code, beam_type, specification, capacity, capacity_unit,
   width, workshop_id, location_code, status)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.code, '经轴', v.spec, v.capacity, 'M', 250, w.id, v.location_code, v.status
FROM (VALUES
  ('MOCK-BEAM-01', '32S 棉纱深蓝工艺', 1800::numeric, 'MOCK-BEAM-A01', 'OCCUPIED'),
  ('MOCK-BEAM-02', '32S 棉纱灰色工艺', 1600::numeric, 'MOCK-BEAM-A02', 'AVAILABLE')
) AS v(code, spec, capacity, location_code, status)
JOIN public.xinlan_workshop w ON w.tenant_id = '1' AND w.workshop_code = 'MOCK-WEAVE'
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_beam b
  WHERE b.tenant_id = '1' AND b.beam_code = v.code
);

INSERT INTO public.xinlan_comb
  (tenant_id, tenant_name, comb_code, comb_no, specification, width, workshop_id, location_code, status)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.code, v.comb_no, v.spec, 250, w.id, v.location_code, 'AVAILABLE'
FROM (VALUES
  ('MOCK-COMB-01', 'MOCK-001', '130 齿/10cm', 'MOCK-COMB-A01'),
  ('MOCK-COMB-02', 'MOCK-002', '128 齿/10cm', 'MOCK-COMB-A02')
) AS v(code, comb_no, spec, location_code)
JOIN public.xinlan_workshop w ON w.tenant_id = '1' AND w.workshop_code = 'MOCK-WEAVE'
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_comb c
  WHERE c.tenant_id = '1' AND c.comb_code = v.code
);

INSERT INTO public.xinlan_process_route
  (tenant_id, tenant_name, route_code, route_version, product_id, effective_from,
   status, source_system, source_version)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.route_code, 'V1', p.id, '2026-08-17 00:00+08', 'ACTIVE', 'MOCK', 'MOCK-V2'
FROM (VALUES
  ('MOCK-ROUTE-BLUE', 'MOCK-FABRIC-BLUE'),
  ('MOCK-ROUTE-GRAY', 'MOCK-FABRIC-GRAY')
) AS v(route_code, product_code)
JOIN public.xinlan_product p ON p.tenant_id = '1' AND p.product_code = v.product_code
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_process_route r
  WHERE r.tenant_id = '1' AND r.route_code = v.route_code AND r.route_version = 'V1'
);

INSERT INTO public.xinlan_process_operation
  (tenant_id, tenant_name, route_id, operation_id, seq_no, duration_mode, standard_qty,
   quantity_unit, standard_minutes, setup_minutes, changeover_minutes, min_transfer_minutes,
   resource_type, can_outsource, status)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       r.id, o.id, v.seq_no, 'BY_QUANTITY', 100, 'M', v.standard_minutes,
       v.setup_minutes, v.changeover_minutes, v.transfer_minutes, 'MACHINE', FALSE, 'ACTIVE'
FROM (VALUES
  ('MOCK-ROUTE-BLUE', 'MOCK-WEAVING', 1, 55, 45, 20, 30),
  ('MOCK-ROUTE-BLUE', 'MOCK-DYEING', 2, 70, 60, 30, 45),
  ('MOCK-ROUTE-BLUE', 'MOCK-FINISHING', 3, 35, 30, 15, 0),
  ('MOCK-ROUTE-GRAY', 'MOCK-WEAVING', 1, 55, 45, 20, 30),
  ('MOCK-ROUTE-GRAY', 'MOCK-DYEING', 2, 70, 60, 30, 45),
  ('MOCK-ROUTE-GRAY', 'MOCK-FINISHING', 3, 35, 30, 15, 0)
) AS v(route_code, operation_code, seq_no, standard_minutes, setup_minutes, changeover_minutes, transfer_minutes)
JOIN public.xinlan_process_route r ON r.tenant_id = '1' AND r.route_code = v.route_code AND r.route_version = 'V1'
JOIN public.xinlan_operation o ON o.tenant_id = '1' AND o.operation_code = v.operation_code
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_process_operation po
  WHERE po.tenant_id = '1' AND po.route_id = r.id AND po.seq_no = v.seq_no AND po.operation_id = o.id
);

INSERT INTO public.xinlan_process_operation_precedence
  (tenant_id, tenant_name, route_id, predecessor_operation_id, successor_operation_id,
   min_lag_minutes, max_lag_minutes)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       r.id, op.id, os.id, v.min_lag, v.max_lag
FROM (VALUES
  ('MOCK-ROUTE-BLUE', 'MOCK-WEAVING', 'MOCK-DYEING', 30, 120),
  ('MOCK-ROUTE-BLUE', 'MOCK-DYEING', 'MOCK-FINISHING', 45, 180),
  ('MOCK-ROUTE-GRAY', 'MOCK-WEAVING', 'MOCK-DYEING', 30, 120),
  ('MOCK-ROUTE-GRAY', 'MOCK-DYEING', 'MOCK-FINISHING', 45, 180)
) AS v(route_code, predecessor_code, successor_code, min_lag, max_lag)
JOIN public.xinlan_process_route r ON r.tenant_id = '1' AND r.route_code = v.route_code AND r.route_version = 'V1'
JOIN public.xinlan_operation op ON op.tenant_id = '1' AND op.operation_code = v.predecessor_code
JOIN public.xinlan_operation os ON os.tenant_id = '1' AND os.operation_code = v.successor_code
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_process_operation_precedence x
  WHERE x.tenant_id = '1' AND x.route_id = r.id
    AND x.predecessor_operation_id = op.id AND x.successor_operation_id = os.id
)
ON CONFLICT DO NOTHING;

INSERT INTO public.xinlan_product_resource_mapping
  (tenant_id, tenant_name, product_id, operation_id, resource_type, resource_code,
   mapping_type, efficiency_factor, min_batch_qty, max_batch_qty, status)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       p.id, o.id, 'MACHINE', v.machine_code, v.mapping_type, v.efficiency, 100, 1800, 'ACTIVE'
FROM (VALUES
  ('MOCK-FABRIC-BLUE', 'MOCK-WEAVING', 'MOCK-WEAVE-01', 'PREFERRED', 1.00::numeric),
  ('MOCK-FABRIC-BLUE', 'MOCK-WEAVING', 'MOCK-WEAVE-02', 'ALLOWED', 0.92::numeric),
  ('MOCK-FABRIC-BLUE', 'MOCK-DYEING', 'MOCK-DYE-01', 'PREFERRED', 1.00::numeric),
  ('MOCK-FABRIC-GRAY', 'MOCK-WEAVING', 'MOCK-WEAVE-02', 'PREFERRED', 1.00::numeric),
  ('MOCK-FABRIC-GRAY', 'MOCK-DYEING', 'MOCK-DYE-01', 'PREFERRED', 1.00::numeric)
) AS v(product_code, operation_code, machine_code, mapping_type, efficiency)
JOIN public.xinlan_product p ON p.tenant_id = '1' AND p.product_code = v.product_code
JOIN public.xinlan_operation o ON o.tenant_id = '1' AND o.operation_code = v.operation_code
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_product_resource_mapping m
  WHERE m.tenant_id = '1' AND m.product_id = p.id AND m.operation_id = o.id
    AND m.resource_type = 'MACHINE' AND m.resource_code = v.machine_code
);

INSERT INTO public.xinlan_bom_item
  (tenant_id, tenant_name, product_id, bom_version, material_id, base_quantity,
   quantity_per, loss_rate, quantity_unit, issue_operation_id, status)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       p.id, 'V1', m.id, 100, v.quantity_per, v.loss_rate, 'KG', o.id, 'ACTIVE'
FROM (VALUES
  ('MOCK-FABRIC-BLUE', 'MOCK-YARN-C32', 'MOCK-WEAVING', 12.0::numeric, 0.03::numeric),
  ('MOCK-FABRIC-BLUE', 'MOCK-DYE-BLUE', 'MOCK-DYEING', 0.8::numeric, 0.05::numeric),
  ('MOCK-FABRIC-GRAY', 'MOCK-YARN-C32', 'MOCK-WEAVING', 12.0::numeric, 0.03::numeric),
  ('MOCK-FABRIC-GRAY', 'MOCK-DYE-GRAY', 'MOCK-DYEING', 0.8::numeric, 0.05::numeric)
) AS v(product_code, material_code, operation_code, quantity_per, loss_rate)
JOIN public.xinlan_product p ON p.tenant_id = '1' AND p.product_code = v.product_code
JOIN public.xinlan_material m ON m.tenant_id = '1' AND m.material_code = v.material_code
JOIN public.xinlan_operation o ON o.tenant_id = '1' AND o.operation_code = v.operation_code
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_bom_item b
  WHERE b.tenant_id = '1' AND b.product_id = p.id AND b.bom_version = 'V1'
    AND b.material_id = m.id AND b.substitute_group_code IS NULL
);

INSERT INTO public.xinlan_inventory_lot
  (tenant_id, tenant_name, lot_no, material_id, warehouse_code, location_code, on_hand_qty,
   quality_status, expiry_at, snapshot_at, source_system, source_version, status)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.lot_no, m.id, v.warehouse_code, v.location_code, v.qty, 'QUALIFIED',
       '2027-08-17 00:00+08', '2026-08-17 08:00+08', 'MOCK', 'MOCK-V2', 'AVAILABLE'
FROM (VALUES
  ('MOCK-LOT-YARN-01', 'MOCK-YARN-C32', 'MOCK-WMS-A', 'A-01', 1200::numeric),
  ('MOCK-LOT-YARN-02', 'MOCK-YARN-C32', 'MOCK-WMS-A', 'A-02', 600::numeric),
  ('MOCK-LOT-BLUE-01', 'MOCK-DYE-BLUE', 'MOCK-WMS-B', 'B-01', 80::numeric),
  ('MOCK-LOT-GRAY-01', 'MOCK-DYE-GRAY', 'MOCK-WMS-B', 'B-02', 90::numeric)
) AS v(lot_no, material_code, warehouse_code, location_code, qty)
JOIN public.xinlan_material m ON m.tenant_id = '1' AND m.material_code = v.material_code
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_inventory_lot l
  WHERE l.tenant_id = '1' AND l.lot_no = v.lot_no
);

INSERT INTO public.xinlan_in_transit_stock
  (tenant_id, tenant_name, shipment_no, purchase_order_no, material_id, supplier_code,
   quantity, expected_arrival_at, actual_received_qty, status, source_system, source_version)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.shipment_no, v.po_no, m.id, v.supplier_code, v.qty, v.arrival_at, v.received_qty,
       v.status, 'MOCK', 'MOCK-V2'
FROM (VALUES
  ('MOCK-SHIP-01', 'MOCK-PO-01', 'MOCK-DYE-BLUE', 'MOCK-SUP-01', 100::numeric, '2026-08-19 10:00+08'::timestamptz, 0::numeric, 'SHIPPED'),
  ('MOCK-SHIP-02', 'MOCK-PO-02', 'MOCK-DYE-GRAY', 'MOCK-SUP-02', 120::numeric, '2026-08-18 15:00+08'::timestamptz, 60::numeric, 'PART_RECEIVED')
) AS v(shipment_no, po_no, material_code, supplier_code, qty, arrival_at, received_qty, status)
JOIN public.xinlan_material m ON m.tenant_id = '1' AND m.material_code = v.material_code
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_in_transit_stock s
  WHERE s.tenant_id = '1' AND s.shipment_no = v.shipment_no
);

INSERT INTO public.xinlan_leftover_yarn_lot
  (tenant_id, tenant_name, leftover_lot_no, material_id, quantity, specification,
   quality_level, warehouse_code, location_code, snapshot_at, status)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.lot_no, m.id, v.qty, '32S/1', v.quality, 'MOCK-WMS-A', v.location_code,
       '2026-08-17 08:00+08', 'AVAILABLE'
FROM (VALUES
  ('MOCK-LEFT-01', 'MOCK-YARN-C32', 60::numeric, 'A', 'A-09'),
  ('MOCK-LEFT-02', 'MOCK-YARN-C32', 35::numeric, 'B', 'A-10')
) AS v(lot_no, material_code, qty, quality, location_code)
JOIN public.xinlan_material m ON m.tenant_id = '1' AND m.material_code = v.material_code
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_leftover_yarn_lot l
  WHERE l.tenant_id = '1' AND l.leftover_lot_no = v.lot_no
);

INSERT INTO public.xinlan_sales_order
  (tenant_id, tenant_name, sales_order_no, customer_id, order_date, promised_date,
   priority_level, status, source_system, source_version, remark)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.order_no, c.id, v.order_date, v.promised_date, v.priority, 'CONFIRMED', 'MOCK', 'MOCK-V2', v.remark
FROM (VALUES
  ('MOCK-SO-01', 'CUS-001', '2026-08-17'::date, '2026-08-25'::date, 5, '模拟重点客户订单'),
  ('MOCK-SO-02', 'CUS-002', '2026-08-17'::date, '2026-08-29'::date, 3, '模拟常规客户订单')
) AS v(order_no, customer_code, order_date, promised_date, priority, remark)
JOIN public.xinlan_customer c ON c.tenant_id = '1' AND c.customer_code = v.customer_code
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_sales_order s
  WHERE s.tenant_id = '1' AND s.sales_order_no = v.order_no
);

INSERT INTO public.xinlan_sales_order_line
  (tenant_id, tenant_name, sales_order_id, line_no, product_id, color_code, quantity, quantity_unit, status)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1),
       '默认租户'), s.id, v.line_no, p.id, v.color_code, v.qty, 'M', 'CONFIRMED'
FROM (VALUES
  ('MOCK-SO-01', 1, 'MOCK-FABRIC-BLUE', 'BLUE', 1000::numeric),
  ('MOCK-SO-01', 2, 'MOCK-FABRIC-GRAY', 'GRAY', 600::numeric),
  ('MOCK-SO-02', 1, 'MOCK-FABRIC-BLUE', 'BLUE', 800::numeric)
) AS v(order_no, line_no, product_code, color_code, qty)
JOIN public.xinlan_sales_order s ON s.tenant_id = '1' AND s.sales_order_no = v.order_no
JOIN public.xinlan_product p ON p.tenant_id = '1' AND p.product_code = v.product_code
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_sales_order_line l
  WHERE l.tenant_id = '1' AND l.sales_order_id = s.id AND l.line_no = v.line_no
);

INSERT INTO public.xinlan_production_order
  (tenant_id, tenant_name, production_order_no, sales_order_line_id, quantity, quantity_unit,
   status, confirmed_by, confirmed_at)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.order_no, l.id, v.qty, 'M', v.status, CASE WHEN v.status = 'CONFIRMED' THEN 1 ELSE NULL END,
       CASE WHEN v.status = 'CONFIRMED' THEN '2026-08-17 09:00+08'::timestamptz ELSE NULL END
FROM (VALUES
  ('MOCK-MO-01', 'MOCK-SO-01', 1, 1000::numeric, 'CONFIRMED'),
  ('MOCK-MO-02', 'MOCK-SO-01', 2, 600::numeric, 'CONFIRMED'),
  ('MOCK-MO-03', 'MOCK-SO-02', 1, 800::numeric, 'DRAFT')
) AS v(order_no, sales_order_no, line_no, qty, status)
JOIN public.xinlan_sales_order s ON s.tenant_id = '1' AND s.sales_order_no = v.sales_order_no
JOIN public.xinlan_sales_order_line l ON l.tenant_id = '1' AND l.sales_order_id = s.id AND l.line_no = v.line_no
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_production_order p
  WHERE p.tenant_id = '1' AND p.production_order_no = v.order_no
);

INSERT INTO public.xinlan_production_batch
  (tenant_id, tenant_name, batch_no, production_order_id, route_id, quantity, status, material_ready_at)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.batch_no, o.id, r.id, v.qty, v.status, v.ready_at
FROM (VALUES
  ('MOCK-BATCH-01', 'MOCK-MO-01', 'MOCK-ROUTE-BLUE', 500::numeric, 'SCHEDULED', '2026-08-18 08:00+08'::timestamptz),
  ('MOCK-BATCH-02', 'MOCK-MO-01', 'MOCK-ROUTE-BLUE', 500::numeric, 'READY', '2026-08-18 08:00+08'::timestamptz),
  ('MOCK-BATCH-03', 'MOCK-MO-02', 'MOCK-ROUTE-GRAY', 600::numeric, 'MATERIAL_WAIT', NULL::timestamptz),
  ('MOCK-BATCH-04', 'MOCK-MO-03', 'MOCK-ROUTE-BLUE', 800::numeric, 'MATERIAL_WAIT', NULL::timestamptz)
) AS v(batch_no, order_no, route_code, qty, status, ready_at)
JOIN public.xinlan_production_order o ON o.tenant_id = '1' AND o.production_order_no = v.order_no
JOIN public.xinlan_process_route r ON r.tenant_id = '1' AND r.route_code = v.route_code AND r.route_version = 'V1'
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_production_batch b
  WHERE b.tenant_id = '1' AND b.batch_no = v.batch_no
);

INSERT INTO public.xinlan_algorithm_config_version
  (tenant_id, tenant_name, config_version, config_name, config_json, status, effective_at,
   approved_by, approved_at, description)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       'MOCK-CFG-V2', '模拟排程参数', '{"freeze_window_days":3,"priority_weight":60,"delivery_weight":30,"change_weight":10}'::jsonb,
       'ACTIVE', '2026-08-17 08:00+08', 1, '2026-08-17 08:30+08', '用于接口联调的模拟算法配置'
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_algorithm_config_version
  WHERE tenant_id = '1' AND config_version = 'MOCK-CFG-V2'
);

INSERT INTO public.xinlan_schedule_snapshot
  (tenant_id, tenant_name, snapshot_no, snapshot_at, data_watermark, config_version_id, status, source_summary)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       'MOCK-SNAPSHOT-V2', '2026-08-17 09:00+08', 'MOCK-V2', c.id, 'READY',
       '{"orders":2,"order_lines":3,"batches":4,"machines":3,"materials":4}'::jsonb
FROM public.xinlan_algorithm_config_version c
WHERE c.tenant_id = '1' AND c.config_version = 'MOCK-CFG-V2'
  AND NOT EXISTS (
    SELECT 1 FROM public.xinlan_schedule_snapshot
    WHERE tenant_id = '1' AND snapshot_no = 'MOCK-SNAPSHOT-V2'
  );

INSERT INTO public.xinlan_schedule_plan
  (tenant_id, tenant_name, plan_no, plan_name, snapshot_id, config_version_id, status, version,
   objective_value, solver_status, generated_at, confirmed_at, confirmed_by, summary)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.plan_no, v.plan_name, s.id, c.id, v.status, 1, v.objective, 'FEASIBLE',
       v.generated_at, v.confirmed_at, v.confirmed_by, v.summary::jsonb
FROM (VALUES
  ('MOCK-PLAN-A', '模拟主排程方案', 'CONFIRMED', 88.5::numeric, '2026-08-17 09:05+08'::timestamptz, '2026-08-17 09:20+08'::timestamptz, 1, '{"on_time_rate":0.88,"machine_utilization":0.76,"warning_count":1}'),
  ('MOCK-PLAN-B', '模拟备用排程方案', 'DRAFT', 91.2::numeric, '2026-08-17 09:10+08'::timestamptz, NULL::timestamptz, NULL::bigint, '{"on_time_rate":0.92,"machine_utilization":0.81,"warning_count":2}')
) AS v(plan_no, plan_name, status, objective, generated_at, confirmed_at, confirmed_by, summary)
JOIN public.xinlan_schedule_snapshot s ON s.tenant_id = '1' AND s.snapshot_no = 'MOCK-SNAPSHOT-V2'
JOIN public.xinlan_algorithm_config_version c ON c.tenant_id = '1' AND c.config_version = 'MOCK-CFG-V2'
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_schedule_plan p
  WHERE p.tenant_id = '1' AND p.plan_no = v.plan_no
);

INSERT INTO public.xinlan_schedule_plan_metric
  (tenant_id, tenant_name, plan_id, metric_code, metric_name, metric_value, metric_unit)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       p.id, v.metric_code, v.metric_name, v.metric_value, v.metric_unit
FROM (VALUES
  ('MOCK-PLAN-A', 'ON_TIME_RATE', '按期交付率', 88.0::numeric, '%'),
  ('MOCK-PLAN-A', 'MACHINE_UTILIZATION', '设备利用率', 76.0::numeric, '%'),
  ('MOCK-PLAN-A', 'WARNING_COUNT', '预警数量', 1.0::numeric, '条'),
  ('MOCK-PLAN-B', 'ON_TIME_RATE', '按期交付率', 92.0::numeric, '%'),
  ('MOCK-PLAN-B', 'MACHINE_UTILIZATION', '设备利用率', 81.0::numeric, '%'),
  ('MOCK-PLAN-B', 'WARNING_COUNT', '预警数量', 2.0::numeric, '条')
) AS v(plan_no, metric_code, metric_name, metric_value, metric_unit)
JOIN public.xinlan_schedule_plan p ON p.tenant_id = '1' AND p.plan_no = v.plan_no
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_schedule_plan_metric m
  WHERE m.tenant_id = '1' AND m.plan_id = p.id AND m.metric_code = v.metric_code
);

INSERT INTO public.xinlan_schedule_task
  (tenant_id, tenant_name, task_no, plan_id, batch_id, process_operation_id, machine_id, beam_id,
   start_at, end_at, status, lock_state, sequence_no, warning_text)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.task_no, p.id, b.id, po.id, m.id, be.id, v.start_at, v.end_at, v.status,
       v.lock_state, v.sequence_no, v.warning_text
FROM (VALUES
  ('MOCK-TASK-01', 'MOCK-PLAN-A', 'MOCK-BATCH-01', 'MOCK-ROUTE-BLUE', 1, 'MOCK-WEAVE-01', 'MOCK-BEAM-01', '2026-08-18 08:00+08'::timestamptz, '2026-08-18 14:00+08'::timestamptz, 'PLANNED', 'LOCKED', 1, NULL),
  ('MOCK-TASK-02', 'MOCK-PLAN-A', 'MOCK-BATCH-01', 'MOCK-ROUTE-BLUE', 2, 'MOCK-DYE-01', NULL, '2026-08-19 08:00+08'::timestamptz, '2026-08-19 15:00+08'::timestamptz, 'PLANNED', 'LOCKED', 2, NULL),
  ('MOCK-TASK-03', 'MOCK-PLAN-A', 'MOCK-BATCH-01', 'MOCK-ROUTE-BLUE', 3, 'MOCK-WEAVE-02', NULL, '2026-08-20 08:00+08'::timestamptz, '2026-08-20 12:00+08'::timestamptz, 'PLANNED', 'UNLOCKED', 3, NULL),
  ('MOCK-TASK-04', 'MOCK-PLAN-A', 'MOCK-BATCH-02', 'MOCK-ROUTE-BLUE', 1, 'MOCK-WEAVE-01', 'MOCK-BEAM-02', '2026-08-18 14:30+08'::timestamptz, '2026-08-19 08:00+08'::timestamptz, 'PLANNED', 'UNLOCKED', 1, NULL),
  ('MOCK-TASK-05', 'MOCK-PLAN-A', 'MOCK-BATCH-03', 'MOCK-ROUTE-GRAY', 1, 'MOCK-WEAVE-02', 'MOCK-BEAM-02', '2026-08-19 08:00+08'::timestamptz, '2026-08-19 14:00+08'::timestamptz, 'PLANNED', 'UNLOCKED', 1, '灰色染料到货后开始'),
  ('MOCK-TASK-06', 'MOCK-PLAN-B', 'MOCK-BATCH-04', 'MOCK-ROUTE-BLUE', 1, 'MOCK-WEAVE-02', 'MOCK-BEAM-01', '2026-08-21 08:00+08'::timestamptz, '2026-08-21 16:00+08'::timestamptz, 'PLANNED', 'UNLOCKED', 1, '备用方案任务')
) AS v(task_no, plan_no, batch_no, route_code, seq_no, machine_code, beam_code, start_at, end_at, status, lock_state, sequence_no, warning_text)
JOIN public.xinlan_schedule_plan p ON p.tenant_id = '1' AND p.plan_no = v.plan_no
JOIN public.xinlan_production_batch b ON b.tenant_id = '1' AND b.batch_no = v.batch_no
JOIN public.xinlan_process_route r ON r.tenant_id = '1' AND r.route_code = v.route_code AND r.route_version = 'V1'
JOIN public.xinlan_process_operation po ON po.tenant_id = '1' AND po.route_id = r.id AND po.seq_no = v.seq_no
JOIN public.xinlan_machine m ON m.tenant_id = '1' AND m.machine_code = v.machine_code
LEFT JOIN public.xinlan_beam be ON be.tenant_id = '1' AND be.beam_code = v.beam_code
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_schedule_task t
  WHERE t.tenant_id = '1' AND t.task_no = v.task_no
);

INSERT INTO public.xinlan_task_precedence
  (tenant_id, tenant_name, predecessor_task_id, successor_task_id, min_transfer_minutes)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       t1.id, t2.id, v.transfer_minutes
FROM (VALUES
  ('MOCK-TASK-01', 'MOCK-TASK-02', 30),
  ('MOCK-TASK-02', 'MOCK-TASK-03', 45),
  ('MOCK-TASK-04', 'MOCK-TASK-05', 30)
) AS v(predecessor_no, successor_no, transfer_minutes)
JOIN public.xinlan_schedule_task t1 ON t1.tenant_id = '1' AND t1.task_no = v.predecessor_no
JOIN public.xinlan_schedule_task t2 ON t2.tenant_id = '1' AND t2.task_no = v.successor_no
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_task_precedence x
  WHERE x.tenant_id = '1' AND x.predecessor_task_id = t1.id AND x.successor_task_id = t2.id
);

INSERT INTO public.xinlan_resource_reservation
  (tenant_id, tenant_name, task_id, resource_type, resource_code, reserved_from,
   reserved_to, status)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       t.id, v.resource_type, v.resource_code, t.start_at, t.end_at, 'HELD'
FROM (VALUES
  ('MOCK-TASK-01', 'MACHINE', 'MOCK-WEAVE-01'),
  ('MOCK-TASK-01', 'BEAM', 'MOCK-BEAM-01'),
  ('MOCK-TASK-02', 'MACHINE', 'MOCK-DYE-01'),
  ('MOCK-TASK-04', 'MACHINE', 'MOCK-WEAVE-01'),
  ('MOCK-TASK-05', 'MACHINE', 'MOCK-WEAVE-02')
) AS v(task_no, resource_type, resource_code)
JOIN public.xinlan_schedule_task t ON t.tenant_id = '1' AND t.task_no = v.task_no
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_resource_reservation r
  WHERE r.tenant_id = '1' AND r.task_id = t.id
    AND r.resource_type = v.resource_type AND r.resource_code = v.resource_code
);

INSERT INTO public.xinlan_material_allocation
  (tenant_id, tenant_name, batch_id, task_id, material_id, source_type, source_id,
   allocated_qty, required_at, status)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       b.id, t.id, m.id, 'INVENTORY', l.id, v.qty, t.start_at, 'HELD'
FROM (VALUES
  ('MOCK-BATCH-01', 'MOCK-TASK-01', 'MOCK-YARN-C32', 'MOCK-LOT-YARN-01', 120::numeric),
  ('MOCK-BATCH-01', 'MOCK-TASK-02', 'MOCK-DYE-BLUE', 'MOCK-LOT-BLUE-01', 8::numeric),
  ('MOCK-BATCH-02', 'MOCK-TASK-04', 'MOCK-YARN-C32', 'MOCK-LOT-YARN-02', 72::numeric),
  ('MOCK-BATCH-03', 'MOCK-TASK-05', 'MOCK-DYE-GRAY', 'MOCK-LOT-GRAY-01', 10::numeric)
) AS v(batch_no, task_no, material_code, lot_no, qty)
JOIN public.xinlan_production_batch b ON b.tenant_id = '1' AND b.batch_no = v.batch_no
JOIN public.xinlan_schedule_task t ON t.tenant_id = '1' AND t.task_no = v.task_no
JOIN public.xinlan_material m ON m.tenant_id = '1' AND m.material_code = v.material_code
JOIN public.xinlan_inventory_lot l ON l.tenant_id = '1' AND l.lot_no = v.lot_no
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_material_allocation a
  WHERE a.tenant_id = '1' AND a.batch_id = b.id AND a.task_id = t.id AND a.material_id = m.id
);

INSERT INTO public.xinlan_schedule_lock_event
  (tenant_id, tenant_name, event_no, batch_id, plan_id, action, reason_code, reason_text, operated_by, operated_at)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.event_no, b.id, p.id, v.action, v.reason_code, v.reason_text, 1, v.operated_at
FROM (VALUES
  ('MOCK-LOCK-01', 'MOCK-BATCH-01', 'MOCK-PLAN-A', 'LOCK', 'FREEZE_WINDOW', '重点订单进入冻结窗口', '2026-08-17 09:20+08'::timestamptz),
  ('MOCK-UNLOCK-01', 'MOCK-BATCH-03', 'MOCK-PLAN-A', 'UNLOCK', 'MATERIAL_DELAY', '等待灰色染料到货，暂时解除锁定', '2026-08-17 09:30+08'::timestamptz)
) AS v(event_no, batch_no, plan_no, action, reason_code, reason_text, operated_at)
JOIN public.xinlan_production_batch b ON b.tenant_id = '1' AND b.batch_no = v.batch_no
JOIN public.xinlan_schedule_plan p ON p.tenant_id = '1' AND p.plan_no = v.plan_no
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_schedule_lock_event e
  WHERE e.tenant_id = '1' AND e.event_no = v.event_no
);

INSERT INTO public.xinlan_schedule_change_audit
  (tenant_id, tenant_name, plan_id, task_id, change_type, before_json, after_json,
   reason_text, operated_by, operated_at)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       p.id, t.id, 'RESOURCE_CHANGE',
       '{"machine_code":"MOCK-WEAVE-01","start_at":"2026-08-18T08:00:00+08:00"}'::jsonb,
       '{"machine_code":"MOCK-WEAVE-02","start_at":"2026-08-18T08:00:00+08:00"}'::jsonb,
       '模拟设备故障后的排程调整', 1, '2026-08-17 09:40+08'
FROM public.xinlan_schedule_plan p
JOIN public.xinlan_schedule_task t ON t.tenant_id = '1' AND t.task_no = 'MOCK-TASK-01'
WHERE p.tenant_id = '1' AND p.plan_no = 'MOCK-PLAN-A'
  AND NOT EXISTS (
    SELECT 1 FROM public.xinlan_schedule_change_audit a
    WHERE a.tenant_id = '1' AND a.plan_id = p.id AND a.task_id = t.id AND a.change_type = 'RESOURCE_CHANGE'
  );

INSERT INTO public.xinlan_equipment_fault
  (tenant_id, tenant_name, fault_no, machine_id, fault_at, expected_recover_at,
   severity, status, fault_description)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.fault_no, m.id, v.fault_at, v.expected_recover_at, v.severity, v.status, v.description
FROM (VALUES
  ('MOCK-FAULT-01', 'MOCK-WEAVE-02', '2026-08-17 07:30+08'::timestamptz, '2026-08-17 11:00+08'::timestamptz, 'MEDIUM', 'RESTORED', '模拟织机张力传感器报警'),
  ('MOCK-FAULT-02', 'MOCK-DYE-01', '2026-08-17 13:00+08'::timestamptz, '2026-08-18 08:00+08'::timestamptz, 'HIGH', 'ACCEPTED', '模拟染色机温控异常')
) AS v(fault_no, machine_code, fault_at, expected_recover_at, severity, status, description)
JOIN public.xinlan_machine m ON m.tenant_id = '1' AND m.machine_code = v.machine_code
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_equipment_fault f
  WHERE f.tenant_id = '1' AND f.fault_no = v.fault_no
);

INSERT INTO public.xinlan_resource_calendar
  (tenant_id, tenant_name, resource_type, resource_code, calendar_type, start_at, end_at,
   shift_name, reason, source_system, source_version, status)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.resource_type, v.resource_code, v.calendar_type, v.start_at, v.end_at, v.shift_name,
       v.reason, 'MOCK', 'MOCK-V2', 'ACTIVE'
FROM (VALUES
  ('MACHINE', 'MOCK-WEAVE-01', 'WORK', '2026-08-18 08:00+08'::timestamptz, '2026-08-18 17:00+08'::timestamptz, '白班', '模拟正常生产'),
  ('MACHINE', 'MOCK-WEAVE-02', 'WORK', '2026-08-18 08:00+08'::timestamptz, '2026-08-18 17:00+08'::timestamptz, '白班', '模拟正常生产'),
  ('MACHINE', 'MOCK-DYE-01', 'MAINTENANCE', '2026-08-17 13:00+08'::timestamptz, '2026-08-18 08:00+08'::timestamptz, NULL, '模拟温控维修')
) AS v(resource_type, resource_code, calendar_type, start_at, end_at, shift_name, reason)
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_resource_calendar c
  WHERE c.tenant_id = '1' AND c.resource_type = v.resource_type
    AND c.resource_code = v.resource_code AND c.start_at = v.start_at
);

INSERT INTO public.xinlan_production_report
  (tenant_id, tenant_name, report_no, task_id, batch_id, machine_id, report_type, reported_at,
   good_qty, scrap_qty, quantity_unit, is_valid, source_system, source_version)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.report_no, t.id, b.id, m.id, v.report_type, v.reported_at, v.good_qty, v.scrap_qty,
       'M', TRUE, 'MOCK-MES', 'MOCK-V2'
FROM (VALUES
  ('MOCK-REPORT-01', 'MOCK-TASK-01', 'MOCK-BATCH-01', 'MOCK-WEAVE-01', 'START', '2026-08-18 08:05+08'::timestamptz, 0::numeric, 0::numeric),
  ('MOCK-REPORT-02', 'MOCK-TASK-01', 'MOCK-BATCH-01', 'MOCK-WEAVE-01', 'PROGRESS', '2026-08-18 12:00+08'::timestamptz, 320::numeric, 4::numeric),
  ('MOCK-REPORT-03', 'MOCK-TASK-01', 'MOCK-BATCH-01', 'MOCK-WEAVE-01', 'COMPLETE', '2026-08-18 14:05+08'::timestamptz, 492::numeric, 8::numeric)
) AS v(report_no, task_no, batch_no, machine_code, report_type, reported_at, good_qty, scrap_qty)
JOIN public.xinlan_schedule_task t ON t.tenant_id = '1' AND t.task_no = v.task_no
JOIN public.xinlan_production_batch b ON b.tenant_id = '1' AND b.batch_no = v.batch_no
JOIN public.xinlan_machine m ON m.tenant_id = '1' AND m.machine_code = v.machine_code
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_production_report r
  WHERE r.tenant_id = '1' AND r.report_no = v.report_no
);

INSERT INTO public.xinlan_split_proposal
  (tenant_id, tenant_name, proposal_no, snapshot_id, production_order_id, total_quantity,
   split_count, score, risk_level, status, confirmed_reason)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       'MOCK-SPLIT-01', s.id, o.id, 1000, 2, 86.5, 'LOW', 'PROPOSED', '模拟按设备能力拆分'
FROM public.xinlan_schedule_snapshot s
JOIN public.xinlan_production_order o ON o.tenant_id = '1' AND o.production_order_no = 'MOCK-MO-01'
WHERE s.tenant_id = '1' AND s.snapshot_no = 'MOCK-SNAPSHOT-V2'
  AND NOT EXISTS (
    SELECT 1 FROM public.xinlan_split_proposal p
    WHERE p.tenant_id = '1' AND p.proposal_no = 'MOCK-SPLIT-01'
  );

INSERT INTO public.xinlan_split_proposal_item
  (tenant_id, tenant_name, split_proposal_id, split_seq, quantity, expected_finish_at, status)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       p.id, v.seq_no, v.qty, v.finish_at, 'PROPOSED'
FROM (VALUES
  (1, 500::numeric, '2026-08-20 16:00+08'::timestamptz),
  (2, 500::numeric, '2026-08-21 16:00+08'::timestamptz)
) AS v(seq_no, qty, finish_at)
JOIN public.xinlan_split_proposal p ON p.tenant_id = '1' AND p.proposal_no = 'MOCK-SPLIT-01'
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_split_proposal_item i
  WHERE i.tenant_id = '1' AND i.split_proposal_id = p.id AND i.split_seq = v.seq_no
);

INSERT INTO public.xinlan_merge_proposal
  (tenant_id, tenant_name, proposal_no, snapshot_id, config_version_id, operation_id,
   process_fingerprint, color_match_type, total_quantity, score, risk_level, status)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       'MOCK-MERGE-01', s.id, c.id, o.id, 'MOCK-32S-130CM', 'SIMILAR', 1400, 78.2,
       'MEDIUM', 'PROPOSED'
FROM public.xinlan_schedule_snapshot s
JOIN public.xinlan_algorithm_config_version c ON c.tenant_id = '1' AND c.config_version = 'MOCK-CFG-V2'
JOIN public.xinlan_operation o ON o.tenant_id = '1' AND o.operation_code = 'MOCK-WEAVING'
WHERE s.tenant_id = '1' AND s.snapshot_no = 'MOCK-SNAPSHOT-V2'
  AND NOT EXISTS (
    SELECT 1 FROM public.xinlan_merge_proposal p
    WHERE p.tenant_id = '1' AND p.proposal_no = 'MOCK-MERGE-01'
  );

INSERT INTO public.xinlan_merge_proposal_item
  (tenant_id, tenant_name, merge_proposal_id, production_order_id, quantity)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       p.id, o.id, v.qty
FROM (VALUES
  ('MOCK-MERGE-01', 'MOCK-MO-01', 800::numeric),
  ('MOCK-MERGE-01', 'MOCK-MO-02', 600::numeric)
) AS v(proposal_no, order_no, qty)
JOIN public.xinlan_merge_proposal p ON p.tenant_id = '1' AND p.proposal_no = v.proposal_no
JOIN public.xinlan_production_order o ON o.tenant_id = '1' AND o.production_order_no = v.order_no
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_merge_proposal_item i
  WHERE i.tenant_id = '1' AND i.merge_proposal_id = p.id AND i.production_order_id = o.id
);

INSERT INTO public.xinlan_purchase_requirement
  (tenant_id, tenant_name, requirement_no, material_id, batch_id, generated_plan_id,
   gross_required_qty, available_qty, shortage_qty, suggested_purchase_qty,
   required_at, suggested_order_at, status)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.requirement_no, m.id, b.id, p.id, v.gross_qty, v.available_qty, v.shortage_qty,
       v.purchase_qty, v.required_at, v.order_at, v.status
FROM (VALUES
  ('MOCK-PUR-01', 'MOCK-DYE-BLUE', 'MOCK-BATCH-01', 'MOCK-PLAN-A', 16::numeric, 8::numeric, 8::numeric, 40::numeric, '2026-08-19 08:00+08'::timestamptz, '2026-08-17 10:00+08'::timestamptz, 'PROPOSED'),
  ('MOCK-PUR-02', 'MOCK-DYE-GRAY', 'MOCK-BATCH-03', 'MOCK-PLAN-A', 20::numeric, 10::numeric, 10::numeric, 40::numeric, '2026-08-19 08:00+08'::timestamptz, '2026-08-17 10:00+08'::timestamptz, 'CONFIRMED'),
  ('MOCK-PUR-03', 'MOCK-YARN-C32', 'MOCK-BATCH-04', 'MOCK-PLAN-B', 120::numeric, 80::numeric, 40::numeric, 60::numeric, '2026-08-21 08:00+08'::timestamptz, '2026-08-18 10:00+08'::timestamptz, 'SENT')
) AS v(requirement_no, material_code, batch_no, plan_no, gross_qty, available_qty, shortage_qty, purchase_qty, required_at, order_at, status)
JOIN public.xinlan_material m ON m.tenant_id = '1' AND m.material_code = v.material_code
JOIN public.xinlan_production_batch b ON b.tenant_id = '1' AND b.batch_no = v.batch_no
JOIN public.xinlan_schedule_plan p ON p.tenant_id = '1' AND p.plan_no = v.plan_no
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_purchase_requirement r
  WHERE r.tenant_id = '1' AND r.requirement_no = v.requirement_no
);

INSERT INTO public.xinlan_recommendation_evidence
  (tenant_id, tenant_name, recommendation_no, target_type, target_id, history_batch_id,
   similarity, feature_json, rank_no, feedback, feedback_reason)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.recommendation_no, v.target_type, v.target_id, b.id, v.similarity, v.feature_json::jsonb,
       1, 'PENDING', NULL
FROM (VALUES
  ('MOCK-REC-01', 'BATCH', 'MOCK-BATCH-01', 0.91::numeric, '{"reason":"相同产品历史上优先使用 MOCK-WEAVE-01","machine_code":"MOCK-WEAVE-01"}'),
  ('MOCK-REC-02', 'MATERIAL', 'MOCK-DYE-BLUE', 0.88::numeric, '{"reason":"在途染料可缓解库存缺口","shortage_qty":8}')
) AS v(recommendation_no, target_type, target_id, similarity, feature_json)
JOIN public.xinlan_production_batch b ON b.tenant_id = '1' AND b.batch_no = 'MOCK-BATCH-01'
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_recommendation_evidence r
  WHERE r.tenant_id = '1' AND r.recommendation_no = v.recommendation_no AND r.rank_no = 1
);

INSERT INTO public.xinlan_forecast_history
  (tenant_id, tenant_name, prediction_no, snapshot_id, request_json, feasibility,
   expected_finish_at, risk_finish_at, bottleneck_json, material_gap_json, suggestion_json,
   confidence, accepted_order_id, expires_at)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.prediction_no, s.id, jsonb_build_object('sales_order_no', v.order_no), v.feasibility, v.expected_finish_at,
       v.risk_finish_at, v.bottleneck_json::jsonb, v.material_gap_json::jsonb,
       v.suggestion_json::jsonb, v.confidence, o.id, '2026-08-25 23:59+08'
FROM (VALUES
  ('MOCK-PRED-01', 'MOCK-SO-01', 'FEASIBLE', '2026-08-23 16:00+08'::timestamptz, '2026-08-24 12:00+08'::timestamptz,
   '{"machine":"MOCK-WEAVE-01","load":0.82}', '{"material":"MOCK-DYE-BLUE","gap_qty":0}', '{"suggestion":"优先使用主排程方案"}', 0.90::numeric),
  ('MOCK-PRED-02', 'MOCK-SO-02', 'CRITICAL', '2026-08-28 16:00+08'::timestamptz, '2026-08-30 12:00+08'::timestamptz,
   '{"machine":"MOCK-WEAVE-02","load":0.96}', '{"material":"MOCK-YARN-C32","gap_qty":40}', '{"suggestion":"先采购纱线再确认订单"}', 0.76::numeric)
) AS v(prediction_no, order_no, feasibility, expected_finish_at, risk_finish_at, bottleneck_json, material_gap_json, suggestion_json, confidence)
JOIN public.xinlan_schedule_snapshot s ON s.tenant_id = '1' AND s.snapshot_no = 'MOCK-SNAPSHOT-V2'
JOIN public.xinlan_sales_order o ON o.tenant_id = '1' AND o.sales_order_no = v.order_no
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_forecast_history f
  WHERE f.tenant_id = '1' AND f.prediction_no = v.prediction_no
);

INSERT INTO public.xinlan_code_mapping
  (tenant_id, tenant_name, source_system, entity_type, source_code, target_code, source_version, status)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.source_system, v.entity_type, v.source_code, v.target_code, 'MOCK-V2', 'ACTIVE'
FROM (VALUES
  ('ERP', 'SALES_ORDER', 'MOCK-ERP-SO-01', 'MOCK-SO-01'),
  ('MES', 'MACHINE', 'MOCK-MES-WEAVE-01', 'MOCK-WEAVE-01'),
  ('WMS', 'MATERIAL', 'MOCK-WMS-DYE-BLUE', 'MOCK-DYE-BLUE')
) AS v(source_system, entity_type, source_code, target_code)
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_code_mapping m
  WHERE m.tenant_id = '1' AND m.source_system = v.source_system
    AND m.entity_type = v.entity_type AND m.source_code = v.source_code
);

INSERT INTO public.xinlan_integration_event
  (tenant_id, tenant_name, event_uuid, source_system, event_type, idempotency_key,
   schema_version, source_version, payload, status, retry_count, received_at, processed_at)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.event_uuid::uuid, v.source_system, v.event_type, v.idempotency_key, '1.0', 'MOCK-V2',
       v.payload::jsonb, v.status, v.retry_count, v.received_at, v.processed_at
FROM (VALUES
  ('44444444-4444-4444-8444-444444444444', 'ERP', 'ORDER_CONFIRMED', 'MOCK-EVENT-SO-01', '{"order_no":"MOCK-SO-01","status":"CONFIRMED"}', 'SUCCESS', 0, '2026-08-17 08:20+08'::timestamptz, '2026-08-17 08:21+08'::timestamptz),
  ('55555555-5555-4555-8555-555555555555', 'MES', 'EQUIPMENT_FAULT', 'MOCK-EVENT-FAULT-01', '{"machine_code":"MOCK-DYE-01","fault_no":"MOCK-FAULT-02"}', 'RETRYING', 1, '2026-08-17 13:05+08'::timestamptz, NULL::timestamptz)
) AS v(event_uuid, source_system, event_type, idempotency_key, payload, status, retry_count, received_at, processed_at)
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_integration_event e
  WHERE e.tenant_id = '1' AND e.idempotency_key = v.idempotency_key
);

INSERT INTO public.xinlan_integration_reconciliation
  (tenant_id, tenant_name, system_code, business_date, object_type, source_count,
   target_count, mismatch_count, status, detail_json, checked_at)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.system_code, '2026-08-17', v.object_type, v.source_count, v.target_count,
       v.mismatch_count, v.status, v.detail_json::jsonb, v.checked_at
FROM (VALUES
  ('ERP', 'ORDER', 2::bigint, 2::bigint, 0::bigint, 'MATCHED', '{"missing":[]}', '2026-08-17 09:10+08'::timestamptz),
  ('WMS', 'INVENTORY', 10::bigint, 9::bigint, 1::bigint, 'MISMATCH', '{"missing":["MOCK-DYE-GRAY"]}', '2026-08-17 09:12+08'::timestamptz)
) AS v(system_code, object_type, source_count, target_count, mismatch_count, status, detail_json, checked_at)
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_integration_reconciliation r
  WHERE r.tenant_id = '1' AND r.system_code = v.system_code
    AND r.business_date = '2026-08-17' AND r.object_type = v.object_type
);

INSERT INTO public.xinlan_outbox_event
  (tenant_id, tenant_name, event_uuid, aggregate_type, aggregate_id, event_type,
   idempotency_key, payload, status, retry_count, published_at)
SELECT '1', COALESCE((SELECT tenant_name FROM public.xinlan_customer WHERE tenant_id = '1' LIMIT 1), '默认租户'),
       v.event_uuid::uuid, v.aggregate_type, v.aggregate_id, v.event_type, v.idempotency_key,
       v.payload::jsonb, v.status, 0, v.published_at
FROM (VALUES
  ('66666666-6666-4666-8666-666666666666', 'SCHEDULE_PLAN', 'MOCK-PLAN-A', 'PLAN_CONFIRMED', 'MOCK-OUTBOX-PLAN-A', '{"plan_no":"MOCK-PLAN-A","status":"CONFIRMED"}', 'PUBLISHED', '2026-08-17 09:21+08'::timestamptz),
  ('77777777-7777-4777-8777-777777777777', 'PURCHASE_REQUIREMENT', 'MOCK-PUR-02', 'PURCHASE_CONFIRMED', 'MOCK-OUTBOX-PUR-02', '{"requirement_no":"MOCK-PUR-02","status":"CONFIRMED"}', 'PENDING', NULL::timestamptz)
) AS v(event_uuid, aggregate_type, aggregate_id, event_type, idempotency_key, payload, status, published_at)
WHERE NOT EXISTS (
  SELECT 1 FROM public.xinlan_outbox_event e
  WHERE e.tenant_id = '1' AND e.idempotency_key = v.idempotency_key
);

COMMIT;
