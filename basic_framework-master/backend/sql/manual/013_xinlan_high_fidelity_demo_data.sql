-- Xinlan APS high-fidelity demo data upgrade.
-- Only records created by 012_xinlan_all_modules_demo_seed.sql are changed.
-- Existing non-demo records, users, roles, permissions and tenants are untouched.
-- This script is repeatable: the HF source marker identifies upgraded master data.

BEGIN;

-- One visible tenant name makes the demo pages consistent with the product prototype.
UPDATE public.xinlan_customer
SET tenant_name = '玖蕴智能', source_system = 'ERP', source_version = 'DEMO-HF-20260819', updated_time = now()
WHERE tenant_id = '1' AND (source_version = 'DEMO-20260819' OR source_version = 'DEMO-HF-20260819');

-- Customer master data: the values mirror the Chinese textile-company examples in V3.3.21.
WITH v(old_code, new_code, customer_name, level_code, region_code, priority_score) AS (
    VALUES
      ('DEMO-CUS-01', 'CUST-SXHJ', '绍兴华锦', 'S', 'ZJ-SX', 98),
      ('DEMO-CUS-02', 'CUST-HZJB', '杭州简帛', 'S', 'ZJ-HZ', 96),
      ('DEMO-CUS-03', 'CUST-NBHM', '宁波禾木', 'B', 'ZJ-NB', 82),
      ('DEMO-CUS-04', 'CUST-NBYS', '宁波伊尚', 'A', 'ZJ-NB', 88),
      ('DEMO-CUS-05', 'CUST-SZYJ', '苏州云锦', 'A', 'JS-SZ', 86),
      ('DEMO-CUS-06', 'CUST-HANSUNG', '韩国 HANSUNG', 'S', 'KR-SEOUL', 94),
      ('DEMO-CUS-07', 'CUST-JXRC', '嘉兴瑞成', 'B', 'ZJ-JX', 78),
      ('DEMO-CUS-08', 'CUST-TZHF', '台州华纺', 'A', 'ZJ-TZ', 84),
      ('DEMO-CUS-09', 'CUST-WXLB', '无锡联邦', 'C', 'JS-WX', 68),
      ('DEMO-CUS-10', 'CUST-NJHF', '南京华峰', 'B', 'JS-NJ', 76),
      ('DEMO-CUS-11', 'CUST-SHMY', '上海美雅', 'A', 'SH-SH', 90),
      ('DEMO-CUS-12', 'CUST-FZHL', '福建华丽', 'C', 'FJ-FZ', 64)
)
UPDATE public.xinlan_customer c
SET customer_code = v.new_code, customer_name = v.customer_name, customer_level = v.level_code,
    region_code = v.region_code, priority_score = v.priority_score,
    tenant_name = '玖蕴智能', source_system = 'ERP', source_version = 'DEMO-HF-20260819',
    status = CASE WHEN v.level_code = 'C' THEN 'ACTIVE' ELSE 'ACTIVE' END, updated_time = now()
FROM v
WHERE c.tenant_id = '1' AND (c.customer_code = v.old_code OR c.customer_code = v.new_code
      OR c.source_version = 'DEMO-HF-20260819')
  AND c.id = (SELECT id FROM public.xinlan_customer x WHERE x.tenant_id = '1'
              AND (x.customer_code = v.old_code OR x.customer_code = v.new_code)
              LIMIT 1);

-- Yarn/material master: realistic Chinese suppliers, yarn counts and common textile specs.
WITH v(n, material_code, material_name, specification, supplier) AS (
    VALUES
      (1, 'YARN-C32S', '普梳纯棉纱 C32S', 'C32S/1 精梳棉', '华孚时尚'),
      (2, 'YARN-C40S', '精梳纯棉纱 C40S', 'C40S/1 精梳棉', '魏桥纺织'),
      (3, 'YARN-C60S', '精梳纯棉纱 C60S', 'C60S/1 精梳棉', '鲁泰纺织'),
      (4, 'YARN-JC40S2', '精梳棉股线 JC40S/2', 'JC40S/2', '华孚时尚'),
      (5, 'YARN-TC45S', '涤棉混纺纱 T/C45S', 'T/C45S/1', '江苏大生'),
      (6, 'YARN-OE16S', '气流纺棉纱 OE16S', 'OE16S/1', '百隆东方'),
      (7, 'YARN-POLY150', '涤纶长丝 150D', '150D/48F', '桐昆集团'),
      (8, 'YARN-POLY75', '涤纶长丝 75D', '75D/36F', '盛虹集团'),
      (9, 'YARN-SP40', '氨纶丝 40D', '40D 氨纶', '华峰氨纶'),
      (10, 'YARN-RAYON30', '人造棉纱 R30S', 'R30S/1', '赛得利'),
      (11, 'YARN-LIN16', '亚麻混纺纱 L16S', 'L16S/1', '新申集团'),
      (12, 'YARN-NYLON70', '锦纶长丝 70D', '70D/24F', '福建锦江'),
      (13, 'YARN-CVC32', '棉涤混纺纱 CVC32S', 'CVC32S/1', '鲁泰纺织'),
      (14, 'YARN-CVC45', '棉涤混纺纱 CVC45S', 'CVC45S/1', '江苏大生'),
      (15, 'YARN-MODAL40', '莫代尔纱 Modal40S', 'Modal40S/1', '唐山三友'),
      (16, 'YARN-TENCEL40', '天丝纱 T40S', 'Tencel40S/1', '兰精集团'),
      (17, 'YARN-RECYCLE30', '再生涤纶纱 R30S', 'Recycle PET 30S', '福建百川'),
      (18, 'YARN-COOLMAX', '吸湿排汗纱 Coolmax', 'Coolmax 75D', '台湾远东'),
      (19, 'YARN-ACRYLIC', '腈纶纱 A30S', 'Acrylic30S/1', '浙江兆新'),
      (20, 'YARN-WOOL', '羊毛混纺纱 W30S', 'Wool30S/1', '江苏阳光'),
      (21, 'YARN-BAMBOO', '竹节棉纱 B32S', 'Bamboo32S/1', '山东如意'),
      (22, 'YARN-SLUB', '竹节纱 Slub', 'Slub C16S', '浙江华孚'),
      (23, 'YARN-MELANGE', '花灰纱 Melange', 'Melange C32S', '福建长源'),
      (24, 'YARN-RECYCLE75', '再生涤纶长丝', 'Recycle 75D', '桐昆集团')
)
UPDATE public.xinlan_material m
SET material_code = v.material_code, material_name = v.material_name, specification = v.specification,
    source_system = v.supplier, source_version = 'DEMO-HF-20260819', tenant_name = '玖蕴智能',
    updated_time = now()
FROM v
WHERE m.tenant_id = '1' AND (m.material_code = format('DEMO-YARN-%s', lpad(v.n::text, 2, '0'))
      OR m.material_code = v.material_code OR m.source_version = 'DEMO-HF-20260819')
  AND m.id = (SELECT id FROM public.xinlan_material x WHERE x.tenant_id = '1'
              AND (x.material_code = format('DEMO-YARN-%s', lpad(v.n::text, 2, '0')) OR x.material_code = v.material_code)
              LIMIT 1);

-- Products and routes: fabric names and codes are readable in process and order pages.
WITH v(n, product_code, product_name, spec, color, color_family) AS (
    VALUES
      (1, 'FAB-40S-13372', '纯棉平纹布 40S', '40S*40S 133*72', '本白', '白色系'),
      (2, 'FAB-40S-NAVY', '纯棉平纹布 藏青', '40S*40S 133*72', '藏青', '深色系'),
      (3, 'FAB-60S-WHITE', '高支高密府绸', '60S*60S 200*100', '漂白', '白色系'),
      (4, 'FAB-CVC-PRINT', '棉涤印花坯布', 'CVC45S 110*76', '印花', '花色系'),
      (5, 'FAB-POLY-SPORT', '涤纶运动面料', '150D 280T', '黑色', '深色系'),
      (6, 'FAB-TENCEL', '天丝斜纹面料', 'T40S 120*80', '浅灰', '灰色系'),
      (7, 'FAB-LINEN', '亚麻混纺面料', 'L16S 110*70', '米白', '浅色系'),
      (8, 'FAB-RIBBON', '涤棉弹力面料', 'CVC32S 150*80', '宝蓝', '蓝色系'),
      (9, 'FAB-BAMBOO', '竹纤维家纺面料', 'B32S 128*68', '浅绿', '绿色系'),
      (10, 'FAB-MELANGE', '花灰针织面料', 'Melange 32S', '花灰', '灰色系'),
      (11, 'FAB-RECYCLE', '再生涤纶面料', 'Recycle 75D', '炭黑', '深色系'),
      (12, 'FAB-HOTEL', '酒店床品面料', 'JC40S/2 200*100', '纯白', '白色系')
)
UPDATE public.xinlan_product p
SET product_code = v.product_code, product_name = v.product_name, specification = v.spec,
    default_color = v.color, color_family = v.color_family, source_system = 'PLM',
    source_version = 'DEMO-HF-20260819', tenant_name = '玖蕴智能', updated_time = now()
FROM v
WHERE p.tenant_id = '1' AND (p.product_code = format('DEMO-FAB-%s', lpad(v.n::text, 2, '0'))
      OR p.product_code = v.product_code OR p.source_version = 'DEMO-HF-20260819')
  AND p.id = (SELECT id FROM public.xinlan_product x WHERE x.tenant_id = '1'
              AND (x.product_code = format('DEMO-FAB-%s', lpad(v.n::text, 2, '0')) OR x.product_code = v.product_code)
              LIMIT 1);

UPDATE public.xinlan_process_route r
SET route_code = 'APS-ROUTE-' || right(r.route_code, 2), tenant_name = '玖蕴智能',
    source_system = 'PLM', source_version = 'DEMO-HF-20260819', updated_time = now()
WHERE r.tenant_id = '1' AND (r.route_code LIKE 'DEMO-ROUTE-%' OR r.source_version = 'DEMO-HF-20260819');

-- Equipment, warp beams and combs: business names make the equipment pages scannable.
UPDATE public.xinlan_machine
SET machine_code = CASE WHEN machine_code LIKE 'DEMO-MACHINE-%' THEN 'APS-EQ-' || right(machine_code, 2) ELSE machine_code END,
    tenant_name = '玖蕴智能', machine_name = CASE
      WHEN machine_code = 'DEMO-MACHINE-01' THEN '津田驹喷气织机 01'
      WHEN machine_code = 'DEMO-MACHINE-02' THEN '津田驹喷气织机 02'
      WHEN machine_code = 'DEMO-MACHINE-03' THEN '丰田喷气织机 03'
      WHEN machine_code = 'DEMO-MACHINE-04' THEN '丰田喷气织机 04'
      WHEN machine_code = 'DEMO-MACHINE-05' THEN '津田驹喷气织机 05'
      WHEN machine_code = 'DEMO-MACHINE-06' THEN '津田驹喷气织机 06'
      WHEN machine_code = 'DEMO-MACHINE-07' THEN '丰田喷气织机 07'
      WHEN machine_code = 'DEMO-MACHINE-08' THEN '丰田喷气织机 08'
      WHEN machine_code = 'DEMO-MACHINE-09' THEN '仕上定型机 01'
      WHEN machine_code = 'DEMO-MACHINE-10' THEN '仕上定型机 02'
      WHEN machine_code = 'DEMO-MACHINE-11' THEN '溢流染色机 01'
      WHEN machine_code = 'DEMO-MACHINE-12' THEN '溢流染色机 02'
      ELSE machine_name END,
    production_line_code = CASE WHEN right(machine_code, 2)::integer <= 8 THEN '织造一车间' ELSE '染整一车间' END,
    source_system = 'MES', source_version = 'DEMO-HF-20260819', updated_time = now()
WHERE tenant_id = '1' AND (machine_code LIKE 'DEMO-MACHINE-%' OR source_version = 'DEMO-HF-20260819');

-- Resource calendars and reservations display machine codes too, so they follow the renamed equipment.
UPDATE public.xinlan_resource_calendar
SET resource_code = CASE WHEN resource_code LIKE 'DEMO-MACHINE-%' THEN 'APS-EQ-' || right(resource_code, 2) ELSE resource_code END
WHERE tenant_id = '1' AND resource_code LIKE 'DEMO-MACHINE-%';

UPDATE public.xinlan_resource_reservation rr
SET resource_code = m.machine_code
FROM public.xinlan_schedule_task t
JOIN public.xinlan_machine m ON m.id = t.machine_id
WHERE rr.task_id = t.id AND rr.tenant_id = '1' AND t.task_no LIKE 'DEMO-TASK-%';

UPDATE public.xinlan_beam
SET beam_code = CASE WHEN beam_code LIKE 'DEMO-BEAM-%' THEN 'APS-ZB-' || right(beam_code, 2) ELSE beam_code END,
    tenant_name = '玖蕴智能', specification = CASE
      WHEN right(beam_code, 2) = '01' THEN 'JC40S/2 织轴 1号'
      WHEN right(beam_code, 2) = '02' THEN 'JC40S/2 织轴 2号'
      ELSE 'C40S 织轴 ' || right(beam_code, 2) END,
    location_code = '织轴库-' || lpad(right(beam_code, 2), 2, '0')
WHERE tenant_id = '1' AND (beam_code LIKE 'DEMO-BEAM-%' OR beam_code LIKE 'APS-ZB-%');

UPDATE public.xinlan_comb
SET comb_code = CASE WHEN comb_code LIKE 'DEMO-COMB-%' THEN 'APS-GK-' || right(comb_code, 2) ELSE comb_code END,
    comb_no = CASE WHEN comb_no LIKE 'DEMO-%' THEN 'APS-GK-' || right(comb_no, 3) ELSE comb_no END,
    tenant_name = '玖蕴智能', specification = '钢筘 ' || (120 + row_number)
FROM (SELECT id, row_number() over (order by id) FROM public.xinlan_comb
      WHERE tenant_id = '1' AND (comb_code LIKE 'DEMO-COMB-%' OR comb_code LIKE 'APS-GK-%')) x
WHERE xinlan_comb.id = x.id;

-- Inventory, leftovers, shipments and purchase requirements: realistic warehouse states.
UPDATE public.xinlan_inventory_lot l
SET lot_no = CASE WHEN l.lot_no LIKE 'DEMO-LOT-EXTRA-%' THEN 'APS-LOT-B-' || right(l.lot_no, 2)
                  WHEN l.lot_no LIKE 'DEMO-LOT-%' THEN 'APS-LOT-A-' || right(l.lot_no, 2) ELSE l.lot_no END,
    tenant_name = '玖蕴智能', warehouse_code = CASE WHEN l.warehouse_code IN ('WMS-B', '成品辅料库') THEN '成品辅料库' ELSE '原料一库' END,
    location_code = 'A-' || lpad((l.id % 20 + 1)::text, 2, '0') || '-01', source_system = 'WMS',
    source_version = 'DEMO-HF-20260819', quality_status = CASE WHEN l.on_hand_qty = 0 THEN 'PENDING' ELSE 'QUALIFIED' END,
    updated_time = now()
WHERE l.tenant_id = '1' AND (l.lot_no LIKE 'DEMO-LOT-%' OR l.source_version = 'DEMO-HF-20260819');

UPDATE public.xinlan_leftover_yarn_lot
SET leftover_lot_no = CASE WHEN leftover_lot_no LIKE 'DEMO-LEFT-%' THEN 'APS-HS-' || right(leftover_lot_no, 2) ELSE leftover_lot_no END,
    tenant_name = '玖蕴智能', warehouse_code = '回丝库', location_code = '回丝区-' || right(leftover_lot_no, 2),
    snapshot_at = now()
WHERE tenant_id = '1' AND (leftover_lot_no LIKE 'DEMO-LEFT-%' OR leftover_lot_no LIKE 'APS-HS-%');

UPDATE public.xinlan_in_transit_stock
SET shipment_no = CASE WHEN shipment_no LIKE 'DEMO-SHIP-%' THEN 'APS-ASN-202608-' || right(shipment_no, 2) ELSE shipment_no END,
    purchase_order_no = CASE WHEN purchase_order_no LIKE 'DEMO-PO-%' THEN 'APS-PO-202608-' || right(purchase_order_no, 2) ELSE purchase_order_no END,
    tenant_name = '玖蕴智能', supplier_code = CASE ((id - 1) % 6)
      WHEN 0 THEN 'SUP-HF' WHEN 1 THEN 'SUP-WQ' WHEN 2 THEN 'SUP-LT'
      WHEN 3 THEN 'SUP-DS' WHEN 4 THEN 'SUP-TK' ELSE 'SUP-BL' END,
    source_system = 'ERP', source_version = 'DEMO-HF-20260819', updated_time = now()
WHERE tenant_id = '1' AND (shipment_no LIKE 'DEMO-SHIP-%' OR source_version = 'DEMO-HF-20260819');

UPDATE public.xinlan_purchase_requirement
SET requirement_no = CASE WHEN requirement_no LIKE 'DEMO-PUR-%' THEN 'APS-PR-202608-' || right(requirement_no, 2) ELSE requirement_no END,
    tenant_name = '玖蕴智能', updated_time = now()
WHERE tenant_id = '1' AND (requirement_no LIKE 'DEMO-PUR-%' OR requirement_no LIKE 'PR-202608-%');

-- Orders and production: remove generic English remarks and show common delivery scenarios.
UPDATE public.xinlan_sales_order s
SET sales_order_no = CASE WHEN sales_order_no LIKE 'DEMO-SO-%' THEN 'APS-SO-202608-' || right(sales_order_no, 3) ELSE sales_order_no END,
    tenant_name = '玖蕴智能', source_system = 'ERP', source_version = 'DEMO-HF-20260819',
    remark = CASE WHEN s.priority_level = 5 THEN '重点客户订单，需优先排产'
                  WHEN s.status = 'PENDING' THEN '等待客户交期确认'
                  ELSE '常规面料订单，按期交付' END, updated_time = now()
WHERE s.tenant_id = '1' AND (s.sales_order_no LIKE 'DEMO-SO-%' OR s.source_version = 'DEMO-HF-20260819');

UPDATE public.xinlan_sales_order_line
SET tenant_name = '玖蕴智能', color_code = CASE ((id - 1) % 8)
      WHEN 0 THEN '本白' WHEN 1 THEN '藏青' WHEN 2 THEN '漂白' WHEN 3 THEN '浅灰'
      WHEN 4 THEN '宝蓝' WHEN 5 THEN '炭黑' WHEN 6 THEN '米白' ELSE '花灰' END
WHERE tenant_id = '1' AND sales_order_id IN (
    SELECT id FROM public.xinlan_sales_order WHERE source_version = 'DEMO-HF-20260819'
);

UPDATE public.xinlan_production_order
SET production_order_no = CASE WHEN production_order_no LIKE 'DEMO-MO-%' THEN 'APS-MO-202608-' || right(production_order_no, 3) ELSE production_order_no END,
    tenant_name = '玖蕴智能'
WHERE tenant_id = '1' AND (production_order_no LIKE 'DEMO-MO-%' OR production_order_no LIKE 'APS-MO-202608-%');

UPDATE public.xinlan_production_batch
SET batch_no = CASE WHEN batch_no LIKE 'DEMO-BATCH-%' THEN 'APS-PB-202608-' || right(batch_no, 3) ELSE batch_no END,
    tenant_name = '玖蕴智能'
WHERE tenant_id = '1' AND (batch_no LIKE 'DEMO-BATCH-%' OR batch_no LIKE 'APS-PB-202608-%');

-- Fault and scheduling pages: use workshop terms and understandable plan metrics.
UPDATE public.xinlan_equipment_fault
SET fault_no = CASE WHEN fault_no LIKE 'DEMO-FAULT-%' THEN 'APS-FAULT-202608-' || right(fault_no, 2) ELSE fault_no END,
    tenant_name = '玖蕴智能', fault_description = CASE
      WHEN severity = 'HIGH' THEN '织机经纱断头率异常，需立即停机检查'
      WHEN severity = 'MEDIUM' THEN '织机纬停次数偏高，安排维修员处理'
      ELSE '设备温度波动，纳入巡检计划' END
WHERE tenant_id = '1' AND (fault_no LIKE 'DEMO-FAULT-%' OR fault_no LIKE 'APS-FAULT-202608-%');

UPDATE public.xinlan_schedule_snapshot
SET snapshot_no = CASE WHEN snapshot_no LIKE 'DEMO-SNAPSHOT-%' THEN 'APS-SNAP-202608-' || right(snapshot_no, 2) ELSE snapshot_no END,
    tenant_name = '玖蕴智能'
WHERE tenant_id = '1' AND (snapshot_no LIKE 'DEMO-SNAPSHOT-%' OR snapshot_no LIKE 'APS-SNAP-202608-%');

UPDATE public.xinlan_schedule_plan
SET plan_no = CASE WHEN plan_no LIKE 'DEMO-PLAN-%' THEN 'APS-PLAN-202608-' || right(plan_no, 2) ELSE plan_no END,
    tenant_name = '玖蕴智能', plan_name = CASE right(plan_no, 2)
      WHEN '01' THEN '织造车间日排程-已确认'
      WHEN '02' THEN '染整车间日排程-草案'
      ELSE '综合车间日排程-待评估' END
WHERE tenant_id = '1' AND (plan_no LIKE 'DEMO-PLAN-%' OR plan_no LIKE 'APS-PLAN-202608-%');

UPDATE public.xinlan_schedule_plan_metric
SET tenant_name = '玖蕴智能', metric_name = CASE metric_code
      WHEN 'ON_TIME_RATE' THEN '按期交付率'
      WHEN 'MACHINE_UTILIZATION' THEN '设备利用率'
      WHEN 'WARNING_COUNT' THEN '排程预警数' ELSE metric_name END
WHERE tenant_id = '1' AND plan_id IN (
    SELECT id FROM public.xinlan_schedule_plan
    WHERE plan_no LIKE 'DEMO-PLAN-%' OR plan_no LIKE 'APS-PLAN-202608-%'
);

UPDATE public.xinlan_schedule_task
SET task_no = CASE WHEN task_no LIKE 'DEMO-TASK-%' THEN 'APS-TASK-202608-' || right(task_no, 3) ELSE task_no END,
    tenant_name = '玖蕴智能', warning_text = CASE WHEN status = 'DELAYED' THEN '物料齐套或设备能力存在风险' ELSE NULL END
WHERE tenant_id = '1' AND (task_no LIKE 'DEMO-TASK-%' OR task_no LIKE 'APS-TASK-202608-%');

UPDATE public.xinlan_resource_reservation
SET tenant_name = '玖蕴智能'
WHERE tenant_id = '1' AND task_id IN (
    SELECT id FROM public.xinlan_schedule_task
    WHERE task_no LIKE 'DEMO-TASK-%' OR task_no LIKE 'APS-TASK-202608-%'
);

UPDATE public.xinlan_resource_calendar
SET tenant_name = '玖蕴智能', shift_name = CASE WHEN calendar_type = 'MAINTENANCE' THEN NULL ELSE '早班 08:00-17:00' END,
    reason = CASE WHEN calendar_type = 'MAINTENANCE' THEN '设备保养停机' ELSE '正常生产班次' END
WHERE tenant_id = '1' AND source_version = 'DEMO-20260819';

UPDATE public.xinlan_production_report
SET report_no = CASE WHEN report_no LIKE 'DEMO-RPT-%' THEN 'APS-RPT-202608-' || right(report_no, 3) ELSE report_no END,
    tenant_name = '玖蕴智能'
WHERE tenant_id = '1' AND (report_no LIKE 'DEMO-RPT-%' OR report_no LIKE 'APS-RPT-202608-%');

COMMIT;

-- Verification examples:
-- SELECT customer_code, customer_name, customer_level, region_code FROM public.xinlan_customer WHERE source_version = 'DEMO-HF-20260819';
-- SELECT material_code, material_name, specification FROM public.xinlan_material WHERE source_version = 'DEMO-HF-20260819';
-- SELECT plan_no, plan_name, status FROM public.xinlan_schedule_plan WHERE plan_no LIKE 'DEMO-PLAN-%';
