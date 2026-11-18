-- 鑫兰辅助排程开发演示数据（PostgreSQL）
-- Manual only: this script is intentionally excluded from startup SQL loading.
-- 用途：本地开发/联调。会删除并重建 xinlan schema，请勿在生产库执行。

BEGIN;

DROP SCHEMA IF EXISTS xinlan CASCADE;
CREATE SCHEMA xinlan;
SET search_path TO xinlan, public;

CREATE TABLE workshop (
  id BIGSERIAL PRIMARY KEY,
  code VARCHAR(32) NOT NULL UNIQUE,
  name VARCHAR(100) NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE'
);

CREATE TABLE machine (
  id BIGSERIAL PRIMARY KEY,
  workshop_id BIGINT NOT NULL REFERENCES workshop(id),
  code VARCHAR(32) NOT NULL UNIQUE,
  name VARCHAR(100) NOT NULL,
  machine_type VARCHAR(40) NOT NULL,
  capacity_per_hour NUMERIC(12,2) NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'IDLE',
  is_active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE resource_calendar (
  id BIGSERIAL PRIMARY KEY,
  workshop_id BIGINT NOT NULL REFERENCES workshop(id),
  calendar_date DATE NOT NULL,
  work_start TIME NOT NULL DEFAULT '08:00',
  work_end TIME NOT NULL DEFAULT '17:00',
  is_workday BOOLEAN NOT NULL DEFAULT TRUE,
  UNIQUE (workshop_id, calendar_date)
);

CREATE TABLE customer (
  id BIGSERIAL PRIMARY KEY,
  code VARCHAR(32) NOT NULL UNIQUE,
  name VARCHAR(120) NOT NULL,
  priority_level INTEGER NOT NULL DEFAULT 3 CHECK (priority_level BETWEEN 1 AND 5),
  contact_name VARCHAR(60),
  contact_phone VARCHAR(32),
  status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE'
);

CREATE TABLE material (
  id BIGSERIAL PRIMARY KEY,
  code VARCHAR(50) NOT NULL UNIQUE,
  name VARCHAR(120) NOT NULL,
  material_type VARCHAR(40) NOT NULL,
  unit VARCHAR(16) NOT NULL DEFAULT 'KG',
  safety_stock NUMERIC(12,2) NOT NULL DEFAULT 0,
  is_active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE inventory_lot (
  id BIGSERIAL PRIMARY KEY,
  material_id BIGINT NOT NULL REFERENCES material(id),
  lot_no VARCHAR(50) NOT NULL UNIQUE,
  warehouse_code VARCHAR(32) NOT NULL,
  quantity NUMERIC(12,2) NOT NULL,
  reserved_quantity NUMERIC(12,2) NOT NULL DEFAULT 0,
  received_at DATE NOT NULL,
  expires_at DATE,
  status VARCHAR(20) NOT NULL DEFAULT 'AVAILABLE'
);

CREATE TABLE process_route (
  id BIGSERIAL PRIMARY KEY,
  route_code VARCHAR(50) NOT NULL UNIQUE,
  product_code VARCHAR(50) NOT NULL,
  product_name VARCHAR(120) NOT NULL,
  version_no VARCHAR(20) NOT NULL DEFAULT 'V1',
  is_active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE process_operation (
  id BIGSERIAL PRIMARY KEY,
  route_id BIGINT NOT NULL REFERENCES process_route(id) ON DELETE CASCADE,
  seq_no INTEGER NOT NULL,
  operation_code VARCHAR(50) NOT NULL,
  operation_name VARCHAR(100) NOT NULL,
  machine_type VARCHAR(40) NOT NULL,
  standard_minutes_per_100m NUMERIC(12,2) NOT NULL,
  setup_minutes INTEGER NOT NULL DEFAULT 30,
  min_transfer_minutes INTEGER NOT NULL DEFAULT 15,
  UNIQUE (route_id, seq_no)
);

CREATE TABLE product_resource_mapping (
  id BIGSERIAL PRIMARY KEY,
  product_code VARCHAR(50) NOT NULL,
  machine_id BIGINT NOT NULL REFERENCES machine(id),
  preference_score INTEGER NOT NULL DEFAULT 50 CHECK (preference_score BETWEEN 0 AND 100),
  UNIQUE (product_code, machine_id)
);

CREATE TABLE beam (
  id BIGSERIAL PRIMARY KEY,
  beam_no VARCHAR(50) NOT NULL UNIQUE,
  workshop_id BIGINT NOT NULL REFERENCES workshop(id),
  yarn_material_id BIGINT NOT NULL REFERENCES material(id),
  color_code VARCHAR(32) NOT NULL,
  length_meter NUMERIC(12,2) NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'AVAILABLE',
  available_at TIMESTAMP NOT NULL
);

CREATE TABLE sales_order (
  id BIGSERIAL PRIMARY KEY,
  order_no VARCHAR(50) NOT NULL UNIQUE,
  customer_id BIGINT NOT NULL REFERENCES customer(id),
  order_date DATE NOT NULL,
  promised_date DATE NOT NULL,
  priority_level INTEGER NOT NULL DEFAULT 3 CHECK (priority_level BETWEEN 1 AND 5),
  status VARCHAR(20) NOT NULL DEFAULT 'CONFIRMED',
  remark VARCHAR(300)
);

CREATE TABLE sales_order_line (
  id BIGSERIAL PRIMARY KEY,
  sales_order_id BIGINT NOT NULL REFERENCES sales_order(id) ON DELETE CASCADE,
  line_no INTEGER NOT NULL,
  product_code VARCHAR(50) NOT NULL,
  product_name VARCHAR(120) NOT NULL,
  color_code VARCHAR(32) NOT NULL,
  quantity_meter NUMERIC(12,2) NOT NULL,
  route_id BIGINT NOT NULL REFERENCES process_route(id),
  UNIQUE (sales_order_id, line_no)
);

CREATE TABLE production_batch (
  id BIGSERIAL PRIMARY KEY,
  batch_no VARCHAR(50) NOT NULL UNIQUE,
  sales_order_line_id BIGINT NOT NULL REFERENCES sales_order_line(id),
  batch_seq INTEGER NOT NULL,
  quantity_meter NUMERIC(12,2) NOT NULL,
  due_date DATE NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
  lock_state VARCHAR(20) NOT NULL DEFAULT 'UNLOCKED'
);

CREATE TABLE schedule_plan (
  id BIGSERIAL PRIMARY KEY,
  plan_no VARCHAR(50) NOT NULL UNIQUE,
  plan_name VARCHAR(120) NOT NULL,
  snapshot_no VARCHAR(50) NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'DRAFT',
  version INTEGER NOT NULL DEFAULT 1,
  generated_at TIMESTAMP NOT NULL,
  confirmed_at TIMESTAMP,
  summary JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE schedule_task (
  id BIGSERIAL PRIMARY KEY,
  task_no VARCHAR(50) NOT NULL UNIQUE,
  plan_id BIGINT NOT NULL REFERENCES schedule_plan(id) ON DELETE CASCADE,
  batch_id BIGINT NOT NULL REFERENCES production_batch(id),
  operation_id BIGINT NOT NULL REFERENCES process_operation(id),
  machine_id BIGINT NOT NULL REFERENCES machine(id),
  beam_id BIGINT REFERENCES beam(id),
  start_at TIMESTAMP NOT NULL,
  end_at TIMESTAMP NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'PLANNED',
  is_locked BOOLEAN NOT NULL DEFAULT FALSE,
  sequence_no INTEGER NOT NULL,
  warning_text VARCHAR(300),
  CHECK (end_at > start_at)
);

CREATE TABLE task_precedence (
  id BIGSERIAL PRIMARY KEY,
  predecessor_task_id BIGINT NOT NULL REFERENCES schedule_task(id) ON DELETE CASCADE,
  successor_task_id BIGINT NOT NULL REFERENCES schedule_task(id) ON DELETE CASCADE,
  min_transfer_minutes INTEGER NOT NULL DEFAULT 15,
  UNIQUE (predecessor_task_id, successor_task_id)
);

CREATE TABLE resource_reservation (
  id BIGSERIAL PRIMARY KEY,
  plan_id BIGINT NOT NULL REFERENCES schedule_plan(id) ON DELETE CASCADE,
  task_id BIGINT REFERENCES schedule_task(id) ON DELETE CASCADE,
  resource_type VARCHAR(30) NOT NULL,
  resource_code VARCHAR(50) NOT NULL,
  start_at TIMESTAMP NOT NULL,
  end_at TIMESTAMP NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'RESERVED'
);

CREATE TABLE material_allocation (
  id BIGSERIAL PRIMARY KEY,
  plan_id BIGINT NOT NULL REFERENCES schedule_plan(id) ON DELETE CASCADE,
  batch_id BIGINT NOT NULL REFERENCES production_batch(id),
  inventory_lot_id BIGINT NOT NULL REFERENCES inventory_lot(id),
  required_quantity NUMERIC(12,2) NOT NULL,
  allocated_quantity NUMERIC(12,2) NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'RESERVED'
);

CREATE TABLE equipment_fault (
  id BIGSERIAL PRIMARY KEY,
  fault_no VARCHAR(50) NOT NULL UNIQUE,
  machine_id BIGINT NOT NULL REFERENCES machine(id),
  started_at TIMESTAMP NOT NULL,
  expected_recover_at TIMESTAMP,
  description VARCHAR(300) NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'OPEN'
);

CREATE TABLE schedule_lock_event (
  id BIGSERIAL PRIMARY KEY,
  event_no VARCHAR(50) NOT NULL UNIQUE,
  batch_id BIGINT NOT NULL REFERENCES production_batch(id),
  plan_id BIGINT NOT NULL REFERENCES schedule_plan(id),
  action VARCHAR(20) NOT NULL CHECK (action IN ('LOCK', 'UNLOCK')),
  reason_text VARCHAR(300),
  operated_by VARCHAR(60) NOT NULL,
  operated_at TIMESTAMP NOT NULL
);

CREATE TABLE recommendation (
  id BIGSERIAL PRIMARY KEY,
  recommendation_no VARCHAR(50) NOT NULL UNIQUE,
  recommendation_type VARCHAR(30) NOT NULL,
  batch_id BIGINT REFERENCES production_batch(id),
  status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
  suggestion_text VARCHAR(500) NOT NULL,
  evidence JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMP NOT NULL
);

CREATE TABLE purchase_requirement (
  id BIGSERIAL PRIMARY KEY,
  requirement_no VARCHAR(50) NOT NULL UNIQUE,
  material_id BIGINT NOT NULL REFERENCES material(id),
  required_quantity NUMERIC(12,2) NOT NULL,
  expected_arrival DATE NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'DRAFT',
  reason_text VARCHAR(300) NOT NULL
);

CREATE INDEX idx_sales_order_promised_date ON sales_order(promised_date);
CREATE INDEX idx_schedule_task_machine_time ON schedule_task(machine_id, start_at, end_at);
CREATE INDEX idx_schedule_task_batch ON schedule_task(batch_id);
CREATE INDEX idx_inventory_lot_material ON inventory_lot(material_id, expires_at);

INSERT INTO workshop (code, name) VALUES
  ('WEAVING', '织造车间'),
  ('DYEING', '染色车间'),
  ('FINISH', '后整理车间');

INSERT INTO machine (workshop_id, code, name, machine_type, capacity_per_hour, status) VALUES
  (1, 'WEAVE-01', '喷气织机 01', 'WEAVING', 120.00, 'IDLE'),
  (1, 'WEAVE-02', '喷气织机 02', 'WEAVING', 110.00, 'RUNNING'),
  (1, 'WEAVE-03', '剑杆织机 03', 'WEAVING', 90.00, 'FAULT'),
  (2, 'DYE-01', '溢流染色机 01', 'DYEING', 150.00, 'IDLE'),
  (2, 'DYE-02', '溢流染色机 02', 'DYEING', 130.00, 'IDLE'),
  (3, 'FIN-01', '定型机 01', 'FINISHING', 180.00, 'IDLE');

INSERT INTO resource_calendar (workshop_id, calendar_date, is_workday) VALUES
  (1, '2026-08-17', TRUE), (1, '2026-08-18', TRUE), (1, '2026-08-19', TRUE), (1, '2026-08-20', TRUE), (1, '2026-08-21', TRUE),
  (2, '2026-08-17', TRUE), (2, '2026-08-18', TRUE), (2, '2026-08-19', TRUE), (2, '2026-08-20', TRUE), (2, '2026-08-21', TRUE),
  (3, '2026-08-17', TRUE), (3, '2026-08-18', TRUE), (3, '2026-08-19', TRUE), (3, '2026-08-20', TRUE), (3, '2026-08-21', TRUE);

INSERT INTO customer (code, name, priority_level, contact_name, contact_phone) VALUES
  ('CUS-001', '杭州锦华纺织有限公司', 5, '张经理', '13800001001'),
  ('CUS-002', '绍兴瑞丰家纺有限公司', 3, '李经理', '13800001002'),
  ('CUS-003', '宁波蓝海面料有限公司', 4, '王经理', '13800001003');

INSERT INTO material (code, name, material_type, unit, safety_stock) VALUES
  ('YARN-C40-WHITE', 'C40 棉纱 白色', 'YARN', 'KG', 300),
  ('YARN-C40-BLUE', 'C40 棉纱 蓝色', 'YARN', 'KG', 250),
  ('DYE-NAVY', '藏青色染料', 'DYE', 'KG', 30),
  ('DYE-GRAY', '银灰色染料', 'DYE', 'KG', 25),
  ('PACK-ROLL', '成品卷包装膜', 'PACKING', 'ROLL', 50);

INSERT INTO inventory_lot (material_id, lot_no, warehouse_code, quantity, reserved_quantity, received_at, expires_at) VALUES
  (1, 'LOT-YW-001', 'WMS-A01', 900, 260, '2026-07-20', '2027-07-20'),
  (1, 'LOT-YW-002', 'WMS-A01', 500, 0, '2026-08-02', '2027-08-02'),
  (2, 'LOT-YB-001', 'WMS-A02', 180, 120, '2026-07-10', '2026-10-10'),
  (3, 'LOT-DN-001', 'WMS-B01', 18, 10, '2026-07-28', '2027-07-28'),
  (4, 'LOT-DG-001', 'WMS-B01', 70, 0, '2026-08-01', '2027-08-01'),
  (5, 'LOT-PK-001', 'WMS-C01', 160, 45, '2026-08-01', '2027-08-01');

INSERT INTO process_route (route_code, product_code, product_name, version_no) VALUES
  ('ROUTE-COTTON-NAVY', 'FAB-COTTON-NAVY', '全棉藏青色家纺布', 'V1'),
  ('ROUTE-COTTON-GRAY', 'FAB-COTTON-GRAY', '全棉银灰色家纺布', 'V1'),
  ('ROUTE-COTTON-WHITE', 'FAB-COTTON-WHITE', '全棉白色坯布', 'V1');

INSERT INTO process_operation (route_id, seq_no, operation_code, operation_name, machine_type, standard_minutes_per_100m, setup_minutes, min_transfer_minutes) VALUES
  (1, 1, 'WEAVING', '织造', 'WEAVING', 55, 45, 30),
  (1, 2, 'DYEING', '染色', 'DYEING', 70, 60, 45),
  (1, 3, 'FINISHING', '后整理', 'FINISHING', 35, 30, 0),
  (2, 1, 'WEAVING', '织造', 'WEAVING', 55, 45, 30),
  (2, 2, 'DYEING', '染色', 'DYEING', 65, 60, 45),
  (2, 3, 'FINISHING', '后整理', 'FINISHING', 35, 30, 0),
  (3, 1, 'WEAVING', '织造', 'WEAVING', 50, 35, 0);

INSERT INTO product_resource_mapping (product_code, machine_id, preference_score) VALUES
  ('FAB-COTTON-NAVY', 1, 95), ('FAB-COTTON-NAVY', 2, 85),
  ('FAB-COTTON-GRAY', 1, 80), ('FAB-COTTON-GRAY', 3, 90),
  ('FAB-COTTON-WHITE', 2, 95), ('FAB-COTTON-WHITE', 3, 75);

INSERT INTO beam (beam_no, workshop_id, yarn_material_id, color_code, length_meter, status, available_at) VALUES
  ('BEAM-202608-001', 1, 1, 'NAVY', 1800, 'IN_USE', '2026-08-17 08:00'),
  ('BEAM-202608-002', 1, 1, 'GRAY', 1600, 'AVAILABLE', '2026-08-17 08:00'),
  ('BEAM-202608-003', 1, 2, 'WHITE', 1200, 'AVAILABLE', '2026-08-18 08:00');

INSERT INTO sales_order (order_no, customer_id, order_date, promised_date, priority_level, status, remark) VALUES
  ('SO-202608-001', 1, '2026-08-10', '2026-08-21', 5, 'CONFIRMED', '重点客户急单'),
  ('SO-202608-002', 2, '2026-08-11', '2026-08-25', 3, 'CONFIRMED', '常规订单'),
  ('SO-202608-003', 3, '2026-08-12', '2026-08-22', 4, 'CONFIRMED', '要求分批交付'),
  ('SO-202608-004', 1, '2026-08-13', '2026-08-28', 2, 'PENDING', '待计划确认');

INSERT INTO sales_order_line (sales_order_id, line_no, product_code, product_name, color_code, quantity_meter, route_id) VALUES
  (1, 1, 'FAB-COTTON-NAVY', '全棉藏青色家纺布', 'NAVY', 1200, 1),
  (2, 1, 'FAB-COTTON-GRAY', '全棉银灰色家纺布', 'GRAY', 1800, 2),
  (3, 1, 'FAB-COTTON-NAVY', '全棉藏青色家纺布', 'NAVY', 800, 1),
  (3, 2, 'FAB-COTTON-WHITE', '全棉白色坯布', 'WHITE', 600, 3),
  (4, 1, 'FAB-COTTON-GRAY', '全棉银灰色家纺布', 'GRAY', 1000, 2);

INSERT INTO production_batch (batch_no, sales_order_line_id, batch_seq, quantity_meter, due_date, status, lock_state) VALUES
  ('PB-202608-001-A', 1, 1, 600, '2026-08-20', 'SCHEDULED', 'LOCKED'),
  ('PB-202608-001-B', 1, 2, 600, '2026-08-21', 'SCHEDULED', 'UNLOCKED'),
  ('PB-202608-002-A', 2, 1, 900, '2026-08-24', 'SCHEDULED', 'UNLOCKED'),
  ('PB-202608-002-B', 2, 2, 900, '2026-08-25', 'PENDING', 'UNLOCKED'),
  ('PB-202608-003-A', 3, 1, 400, '2026-08-21', 'SCHEDULED', 'UNLOCKED'),
  ('PB-202608-003-B', 3, 2, 400, '2026-08-22', 'PENDING', 'UNLOCKED'),
  ('PB-202608-003-C', 4, 1, 600, '2026-08-22', 'PENDING', 'UNLOCKED'),
  ('PB-202608-004-A', 5, 1, 1000, '2026-08-28', 'PENDING', 'UNLOCKED');

INSERT INTO schedule_plan (plan_no, plan_name, snapshot_no, status, version, generated_at, confirmed_at, summary) VALUES
  (
    'PLAN-20260814-A',
    '2026年8月第3周主排程方案',
    'SNAP-20260814-090000',
    'CONFIRMED',
    3,
    '2026-08-14 09:00',
    '2026-08-14 10:20',
    '{"on_time_rate": 0.88, "delayed_orders": 1, "machine_utilization": 0.76, "material_warning_count": 2}'::jsonb
  ),
  (
    'PLAN-20260814-B',
    '2026年8月第3周备选方案',
    'SNAP-20260814-090000',
    'DRAFT',
    1,
    '2026-08-14 09:15',
    NULL,
    '{"on_time_rate": 0.92, "delayed_orders": 0, "machine_utilization": 0.81, "material_warning_count": 3}'::jsonb
  );

INSERT INTO schedule_task (task_no, plan_id, batch_id, operation_id, machine_id, beam_id, start_at, end_at, status, is_locked, sequence_no, warning_text) VALUES
  ('TASK-001', 1, 1, 1, 1, 1, '2026-08-17 08:00', '2026-08-17 14:20', 'PLANNED', TRUE, 1, NULL),
  ('TASK-002', 1, 1, 2, 4, NULL, '2026-08-18 08:00', '2026-08-18 15:30', 'PLANNED', TRUE, 2, NULL),
  ('TASK-003', 1, 1, 3, 6, NULL, '2026-08-19 08:00', '2026-08-19 11:50', 'PLANNED', TRUE, 3, NULL),
  ('TASK-004', 1, 2, 1, 2, 1, '2026-08-17 08:00', '2026-08-17 14:50', 'PLANNED', FALSE, 1, NULL),
  ('TASK-005', 1, 2, 2, 5, NULL, '2026-08-18 08:00', '2026-08-18 16:00', 'PLANNED', FALSE, 2, '藏青色染料库存偏低'),
  ('TASK-006', 1, 2, 3, 6, NULL, '2026-08-19 13:00', '2026-08-19 16:50', 'PLANNED', FALSE, 3, NULL),
  ('TASK-007', 1, 3, 1, 1, 2, '2026-08-18 08:00', '2026-08-18 17:00', 'PLANNED', FALSE, 1, NULL),
  ('TASK-008', 1, 3, 2, 4, NULL, '2026-08-19 08:00', '2026-08-19 17:00', 'PLANNED', FALSE, 2, NULL),
  ('TASK-009', 1, 3, 3, 6, NULL, '2026-08-20 08:00', '2026-08-20 13:45', 'PLANNED', FALSE, 3, NULL),
  ('TASK-010', 1, 5, 1, 2, 1, '2026-08-20 08:00', '2026-08-20 12:40', 'PLANNED', FALSE, 1, '与急单存在资源竞争');

INSERT INTO task_precedence (predecessor_task_id, successor_task_id, min_transfer_minutes) VALUES
  (1, 2, 30), (2, 3, 45),
  (4, 5, 30), (5, 6, 45),
  (7, 8, 30), (8, 9, 45);

INSERT INTO resource_reservation (plan_id, task_id, resource_type, resource_code, start_at, end_at, status) VALUES
  (1, 1, 'MACHINE', 'WEAVE-01', '2026-08-17 08:00', '2026-08-17 14:20', 'RESERVED'),
  (1, 1, 'BEAM', 'BEAM-202608-001', '2026-08-17 08:00', '2026-08-17 14:20', 'RESERVED'),
  (1, 2, 'MACHINE', 'DYE-01', '2026-08-18 08:00', '2026-08-18 15:30', 'RESERVED'),
  (1, 4, 'MACHINE', 'WEAVE-02', '2026-08-17 08:00', '2026-08-17 14:50', 'RESERVED'),
  (1, 5, 'MACHINE', 'DYE-02', '2026-08-18 08:00', '2026-08-18 16:00', 'RESERVED');

INSERT INTO material_allocation (plan_id, batch_id, inventory_lot_id, required_quantity, allocated_quantity, status) VALUES
  (1, 1, 1, 120, 120, 'RESERVED'),
  (1, 2, 1, 120, 120, 'RESERVED'),
  (1, 1, 4, 8, 8, 'RESERVED'),
  (1, 2, 4, 8, 2, 'SHORTAGE'),
  (1, 3, 1, 180, 180, 'RESERVED');

INSERT INTO equipment_fault (fault_no, machine_id, started_at, expected_recover_at, description, status) VALUES
  ('FAULT-20260814-001', 3, '2026-08-14 07:30', '2026-08-18 18:00', '剑杆织机主传动异常，维修中', 'OPEN');

INSERT INTO schedule_lock_event (event_no, batch_id, plan_id, action, reason_text, operated_by, operated_at) VALUES
  ('LOCK-20260814-001', 1, 1, 'LOCK', '重点客户订单已确认，进入冻结窗口', 'planner_admin', '2026-08-14 10:20');

INSERT INTO recommendation (recommendation_no, recommendation_type, batch_id, status, suggestion_text, evidence, created_at) VALUES
  (
    'REC-20260814-001',
    'SPLIT',
    5,
    'PENDING',
    '建议将该批次拆为两批，每批 200 米，优先交付第一批以降低重点客户延期风险。',
    '{"due_date":"2026-08-21","priority":4,"available_machine":"WEAVE-01","risk":"WEAVE-02存在资源竞争"}'::jsonb,
    '2026-08-14 09:30'
  ),
  (
    'REC-20260814-002',
    'MATERIAL',
    2,
    'PENDING',
    '建议采购藏青色染料 40KG，现有可用量不足以覆盖已确认计划。',
    '{"material_code":"DYE-NAVY","available_quantity":8,"required_quantity":16,"shortage_quantity":8}'::jsonb,
    '2026-08-14 09:35'
  );

INSERT INTO purchase_requirement (requirement_no, material_id, required_quantity, expected_arrival, status, reason_text) VALUES
  ('PUR-20260814-001', 3, 40, '2026-08-17', 'DRAFT', '覆盖确认方案与安全库存，避免藏青色订单延期');

COMMIT;

-- 执行完成后可验证：
-- SELECT * FROM xinlan.schedule_task ORDER BY start_at;
-- SELECT * FROM xinlan.inventory_lot;
-- SELECT * FROM xinlan.recommendation;
