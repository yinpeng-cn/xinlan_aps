-- =========================================================
-- 计划池表
-- 来源：从外部系统拉取订单信息
-- 说明：一个订单只对应一个产品
-- 状态说明：
-- 1：未锁定
-- 2：锁定
-- 3：已进入生产计划
-- 4：已开始生产
-- =========================================================

DROP TABLE IF EXISTS jingong_plan_pool CASCADE;

CREATE TABLE jingong_plan_pool (
    plan_pool_id BIGSERIAL PRIMARY KEY,

    order_no VARCHAR(64) NOT NULL,
    customer_short_name VARCHAR(128),
    work_order_no VARCHAR(64),
    work_order_date DATE,
    customer_due_date DATE,
    customer_plan VARCHAR(128),

    product_code VARCHAR(64),
    product_name VARCHAR(128),
    product_spec VARCHAR(256),

    expected_quantity NUMERIC,
    received_set_count NUMERIC,
    scheduled_quantity NUMERIC,

    order_remark VARCHAR(512),
    plan_remark VARCHAR(512),

    order_status SMALLINT NOT NULL,
    urgency_level SMALLINT,

    tenant_id BIGINT,
    tenant_name VARCHAR(128),
    create_time TIMESTAMP,
    update_time TIMESTAMP,

    CONSTRAINT uk_jingong_plan_pool_order_no UNIQUE (order_no),
    CONSTRAINT ck_jingong_plan_pool_order_status CHECK (order_status IN (1, 2, 3, 4)),
    CONSTRAINT ck_jingong_plan_pool_urgency_level CHECK (urgency_level BETWEEN 1 AND 10)
);

COMMENT ON TABLE jingong_plan_pool IS '计划池表';

COMMENT ON COLUMN jingong_plan_pool.plan_pool_id IS '计划池主键ID';
COMMENT ON COLUMN jingong_plan_pool.order_no IS '订单号，从外部系统拉取的订单编号，一个订单只对应一个产品';
COMMENT ON COLUMN jingong_plan_pool.customer_short_name IS '客户简称';
COMMENT ON COLUMN jingong_plan_pool.work_order_no IS '工单号';
COMMENT ON COLUMN jingong_plan_pool.work_order_date IS '工单日期';
COMMENT ON COLUMN jingong_plan_pool.customer_due_date IS '客户交期';
COMMENT ON COLUMN jingong_plan_pool.customer_plan IS '客户计划';
COMMENT ON COLUMN jingong_plan_pool.product_code IS '品号，产品编码';
COMMENT ON COLUMN jingong_plan_pool.product_name IS '品名，产品名称';
COMMENT ON COLUMN jingong_plan_pool.product_spec IS '规格';
COMMENT ON COLUMN jingong_plan_pool.expected_quantity IS '预计产量';
COMMENT ON COLUMN jingong_plan_pool.received_set_count IS '已领套数';
COMMENT ON COLUMN jingong_plan_pool.scheduled_quantity IS '排产数量';
COMMENT ON COLUMN jingong_plan_pool.order_remark IS '订单备注';
COMMENT ON COLUMN jingong_plan_pool.plan_remark IS '计划备注';
COMMENT ON COLUMN jingong_plan_pool.order_status IS '订单状态：1未锁定，2锁定，3已进入生产计划，4已开始生产';
COMMENT ON COLUMN jingong_plan_pool.urgency_level IS '紧急程度，取值范围为1到10，数值越大表示越紧急';
COMMENT ON COLUMN jingong_plan_pool.tenant_id IS '租户ID';
COMMENT ON COLUMN jingong_plan_pool.tenant_name IS '租户名称';
COMMENT ON COLUMN jingong_plan_pool.create_time IS '记录创建时间';
COMMENT ON COLUMN jingong_plan_pool.update_time IS '记录更新时间';

CREATE INDEX idx_jingong_plan_pool_tenant
ON jingong_plan_pool (tenant_id);

CREATE INDEX idx_jingong_plan_pool_work_order_no
ON jingong_plan_pool (work_order_no);

CREATE INDEX idx_jingong_plan_pool_customer_due_date
ON jingong_plan_pool (customer_due_date);

CREATE INDEX idx_jingong_plan_pool_product_code
ON jingong_plan_pool (product_code);

CREATE INDEX idx_jingong_plan_pool_order_status
ON jingong_plan_pool (order_status);

CREATE INDEX idx_jingong_plan_pool_urgency_level
ON jingong_plan_pool (urgency_level);

CREATE INDEX idx_jingong_plan_pool_due_urgency
ON jingong_plan_pool (customer_due_date, urgency_level);

CREATE INDEX idx_jingong_plan_pool_status_due_urgency
ON jingong_plan_pool (order_status, customer_due_date, urgency_level);



-- =========================================================
-- 产品工序映射表
-- 说明：
-- 1. 用于描述一个产品需要经过哪些工序；
-- 2. 一个产品可对应多条工序记录；
-- 3. process_no 表示工序编号，取值 1 到 12，对应 12 道标准工序；
-- 4. process_sort 表示加工顺序，数字越小越先执行；
-- 5. 示例：
--    product_id = 1, process_no = 2, process_sort = 1
--    product_id = 1, process_no = 1, process_sort = 2
--    表示产品1先做工序2，再做工序1。
-- =========================================================

DROP TABLE IF EXISTS jingong_product_process_mapping CASCADE;

CREATE TABLE jingong_product_process_mapping (
    mapping_id BIGSERIAL PRIMARY KEY,
    product_id BIGINT NOT NULL,
    process_no SMALLINT NOT NULL,
    process_sort INT NOT NULL,
    tenant_id BIGINT,
    tenant_name VARCHAR(128),
    create_time TIMESTAMP,
    update_time TIMESTAMP,

    CONSTRAINT ck_jingong_ppm_process_no
        CHECK (process_no BETWEEN 1 AND 12),

    CONSTRAINT ck_jingong_ppm_process_sort
        CHECK (process_sort > 0),

    CONSTRAINT uk_jingong_ppm_product_process
        UNIQUE (product_id, process_no),

    CONSTRAINT uk_jingong_ppm_product_sort
        UNIQUE (product_id, process_sort)
);

COMMENT ON TABLE jingong_product_process_mapping IS '产品工序映射表';

COMMENT ON COLUMN jingong_product_process_mapping.mapping_id IS '产品工序映射主键ID';
COMMENT ON COLUMN jingong_product_process_mapping.product_id IS '产品ID';
COMMENT ON COLUMN jingong_product_process_mapping.process_no IS '工序编号，取值1到12，对应12道标准工序';
COMMENT ON COLUMN jingong_product_process_mapping.process_sort IS '工序排序，数字越小越先执行';
COMMENT ON COLUMN jingong_product_process_mapping.tenant_id IS '租户ID';
COMMENT ON COLUMN jingong_product_process_mapping.tenant_name IS '租户名称';
COMMENT ON COLUMN jingong_product_process_mapping.create_time IS '记录创建时间';
COMMENT ON COLUMN jingong_product_process_mapping.update_time IS '记录更新时间';

CREATE INDEX idx_jingong_ppm_product_id
ON jingong_product_process_mapping (product_id);

CREATE INDEX idx_jingong_ppm_product_sort
ON jingong_product_process_mapping (product_id, process_sort);

CREATE INDEX idx_jingong_ppm_process_no
ON jingong_product_process_mapping (process_no);

CREATE INDEX idx_jingong_ppm_tenant_product
ON jingong_product_process_mapping (tenant_id, product_id);



-- =========================================================
-- 设备工序映射表
-- 说明：
-- 1. 用于描述设备与可做工序之间的对应关系；
-- 2. 一台设备可对应多条记录；
-- 3. 每条记录表示该设备可以完成一道工序；
-- 4. available_process 表示可做工序，取值建议为1到12对应的工序编号。
-- =========================================================

DROP TABLE IF EXISTS jingong_equipment_process_mapping CASCADE;

CREATE TABLE jingong_equipment_process_mapping (
    equipment_id BIGINT,
    equipment_code VARCHAR(32),
    equipment_name VARCHAR(64),
    available_process SMALLINT,
    tenant_id BIGINT,
    tenant_name VARCHAR(128),
    create_time TIMESTAMP,
    update_time TIMESTAMP,

    CONSTRAINT pk_jingong_equipment_process_mapping
        PRIMARY KEY (equipment_id, available_process),

    CONSTRAINT ck_jingong_epm_available_process
        CHECK (available_process BETWEEN 1 AND 12)
);

COMMENT ON TABLE jingong_equipment_process_mapping IS '设备工序映射表';

COMMENT ON COLUMN jingong_equipment_process_mapping.equipment_id IS '设备主键ID，同一设备可对应多条可做工序记录';
COMMENT ON COLUMN jingong_equipment_process_mapping.equipment_code IS '设备编码';
COMMENT ON COLUMN jingong_equipment_process_mapping.equipment_name IS '设备名称';
COMMENT ON COLUMN jingong_equipment_process_mapping.available_process IS '可做工序编号，取值1到12，对应12道标准工序';
COMMENT ON COLUMN jingong_equipment_process_mapping.tenant_id IS '租户ID';
COMMENT ON COLUMN jingong_equipment_process_mapping.tenant_name IS '租户名称';
COMMENT ON COLUMN jingong_equipment_process_mapping.create_time IS '记录创建时间';
COMMENT ON COLUMN jingong_equipment_process_mapping.update_time IS '记录更新时间';

CREATE INDEX idx_jingong_epm_equipment_code
ON jingong_equipment_process_mapping (equipment_code);

CREATE INDEX idx_jingong_epm_available_process
ON jingong_equipment_process_mapping (available_process);

CREATE INDEX idx_jingong_epm_tenant_process
ON jingong_equipment_process_mapping (tenant_id, available_process);

CREATE INDEX idx_jingong_epm_tenant_equipment
ON jingong_equipment_process_mapping (tenant_id, equipment_id);


-- =========================================================
-- 设备状态表
-- 说明：
-- 1. 用于维护设备基础信息和当前状态；
-- 2. 设备与可做工序的关系放在 jingong_equipment_process_mapping；
-- 3. status 取值：开机、待机、维修、关机、故障。
-- =========================================================

DROP TABLE IF EXISTS jingong_equipment_status CASCADE;

CREATE TABLE jingong_equipment_status (
    equipment_id BIGINT PRIMARY KEY,
    equipment_code VARCHAR(32),
    equipment_name VARCHAR(64),
    status VARCHAR(32),
    default_setup_time INT,
    tenant_id BIGINT,
    tenant_name VARCHAR(128),
    create_time TIMESTAMP,
    update_time TIMESTAMP,

    CONSTRAINT ck_jingong_equipment_status
        CHECK (status IN ('开机', '待机', '维修', '关机', '故障'))
);

COMMENT ON TABLE jingong_equipment_status IS '设备状态表';

COMMENT ON COLUMN jingong_equipment_status.equipment_id IS '设备ID';
COMMENT ON COLUMN jingong_equipment_status.equipment_code IS '设备编码';
COMMENT ON COLUMN jingong_equipment_status.equipment_name IS '设备名称';
COMMENT ON COLUMN jingong_equipment_status.status IS '设备状态，取值为开机、待机、维修、关机、故障';
COMMENT ON COLUMN jingong_equipment_status.default_setup_time IS '设备默认换模或准备时间，单位分钟';
COMMENT ON COLUMN jingong_equipment_status.tenant_id IS '租户ID';
COMMENT ON COLUMN jingong_equipment_status.tenant_name IS '租户名称';
COMMENT ON COLUMN jingong_equipment_status.create_time IS '记录创建时间';
COMMENT ON COLUMN jingong_equipment_status.update_time IS '记录更新时间';

CREATE INDEX idx_jingong_equipment_status_code
ON jingong_equipment_status (equipment_code);

CREATE INDEX idx_jingong_equipment_status_status
ON jingong_equipment_status (status);

CREATE INDEX idx_jingong_equipment_status_tenant
ON jingong_equipment_status (tenant_id);

CREATE INDEX idx_jingong_equipment_status_tenant_status
ON jingong_equipment_status (tenant_id, status);

-- ----------------------------
-- Table structure for jingong_processes
-- ----------------------------
DROP TABLE IF EXISTS "public"."jingong_processes";
CREATE TABLE "public"."jingong_processes" (
  "process_id" BIGSERIAL NOT NULL,
  "process_code" varchar(32) COLLATE "pg_catalog"."default",
  "process_name" varchar(64) COLLATE "pg_catalog"."default",
  "std_duration" int4,
  "tenant_id" int8,
  "tenant_name" varchar(128) COLLATE "pg_catalog"."default",
  "create_time" timestamp(6),
  "update_time" timestamp(6)
)
;
COMMENT ON COLUMN "public"."jingong_processes"."process_id" IS '标准工序主键ID';
COMMENT ON COLUMN "public"."jingong_processes"."process_code" IS '标准工序编码';
COMMENT ON COLUMN "public"."jingong_processes"."process_name" IS '标准工序名称';
COMMENT ON COLUMN "public"."jingong_processes"."std_duration" IS '标准工序默认时长，单位分钟';
COMMENT ON COLUMN "public"."jingong_processes"."tenant_id" IS '所属租户ID';
COMMENT ON COLUMN "public"."jingong_processes"."tenant_name" IS '所属租户名称';
COMMENT ON COLUMN "public"."jingong_processes"."create_time" IS '记录创建时间';
COMMENT ON COLUMN "public"."jingong_processes"."update_time" IS '记录更新时间';
COMMENT ON TABLE "public"."jingong_processes" IS '标准工序';

-- ----------------------------
-- Table structure for jingong_sales_order
-- ----------------------------
DROP TABLE IF EXISTS "public"."jingong_sales_order";
CREATE TABLE "public"."jingong_sales_order" (
  "order_no" varchar(64) COLLATE "pg_catalog"."default" NOT NULL,
  "customer" varchar(128) COLLATE "pg_catalog"."default",
  "product" varchar(128) COLLATE "pg_catalog"."default",
  "quantity" numeric,
  "due_time" timestamp(6),
  "priority" int2,
  "tenant_id" int8,
  "tenant_name" varchar(128) COLLATE "pg_catalog"."default",
  "create_time" timestamp(6),
  "update_time" timestamp(6)
)
;
COMMENT ON COLUMN "public"."jingong_sales_order"."order_no" IS '销售订单编号，销售订单业务主键';
COMMENT ON COLUMN "public"."jingong_sales_order"."customer" IS '客户名称';
COMMENT ON COLUMN "public"."jingong_sales_order"."product" IS '产品编码或产品名称，本测试数据中与产品ID数字部分对应';
COMMENT ON COLUMN "public"."jingong_sales_order"."quantity" IS '订单数量';
COMMENT ON COLUMN "public"."jingong_sales_order"."due_time" IS '订单交付截止时间';
COMMENT ON COLUMN "public"."jingong_sales_order"."priority" IS '订单优先级，数值越小优先级越高';
COMMENT ON COLUMN "public"."jingong_sales_order"."tenant_id" IS '所属租户ID，对应租户表tenant_id';
COMMENT ON COLUMN "public"."jingong_sales_order"."tenant_name" IS '所属租户名称，冗余字段便于展示与查询';
COMMENT ON COLUMN "public"."jingong_sales_order"."create_time" IS '记录创建时间';
COMMENT ON COLUMN "public"."jingong_sales_order"."update_time" IS '记录更新时间';
COMMENT ON TABLE "public"."jingong_sales_order" IS '销售订单';

-- ----------------------------
-- Table structure for jingong_system_config
-- ----------------------------
DROP TABLE IF EXISTS "public"."jingong_system_config";
CREATE TABLE "public"."jingong_system_config" (
  "config_id" BIGSERIAL NOT NULL,
  "config_key" varchar(64) COLLATE "pg_catalog"."default",
  "config_value" varchar(256) COLLATE "pg_catalog"."default",
  "description" varchar(512) COLLATE "pg_catalog"."default",
  "tenant_id" int8,
  "tenant_name" varchar(128) COLLATE "pg_catalog"."default",
  "create_time" timestamp(6),
  "update_time" timestamp(6)
)
;
COMMENT ON COLUMN "public"."jingong_system_config"."config_id" IS '系统配置主键ID';
COMMENT ON COLUMN "public"."jingong_system_config"."config_key" IS '配置项键名';
COMMENT ON COLUMN "public"."jingong_system_config"."config_value" IS '配置项取值';
COMMENT ON COLUMN "public"."jingong_system_config"."description" IS '配置项说明';
COMMENT ON COLUMN "public"."jingong_system_config"."tenant_id" IS '所属租户ID';
COMMENT ON COLUMN "public"."jingong_system_config"."tenant_name" IS '所属租户名称';
COMMENT ON COLUMN "public"."jingong_system_config"."create_time" IS '记录创建时间';
COMMENT ON COLUMN "public"."jingong_system_config"."update_time" IS '记录更新时间';
COMMENT ON TABLE "public"."jingong_system_config" IS '系统配置';

-- ----------------------------
-- Table structure for jingong_tenant
-- ----------------------------
DROP TABLE IF EXISTS "public"."jingong_tenant";
CREATE TABLE "public"."jingong_tenant" (
  "tenant_id" BIGSERIAL NOT NULL,
  "tenant_code" varchar(32) COLLATE "pg_catalog"."default",
  "tenant_name" varchar(128) COLLATE "pg_catalog"."default",
  "tenant_type" varchar(32) COLLATE "pg_catalog"."default",
  "parent_tenant_id" int8,
  "contact_name" varchar(32) COLLATE "pg_catalog"."default",
  "contact_phone" varchar(32) COLLATE "pg_catalog"."default",
  "address" varchar(256) COLLATE "pg_catalog"."default",
  "status" varchar(32) COLLATE "pg_catalog"."default",
  "create_time" timestamp(6),
  "update_time" timestamp(6),
  "expire_time" timestamp(6),
  "max_user_count" int4,
  "max_equipment_count" int4,
  "config_json" json
)
;
COMMENT ON COLUMN "public"."jingong_tenant"."tenant_id" IS '租户主键ID';
COMMENT ON COLUMN "public"."jingong_tenant"."tenant_code" IS '租户编码，用于租户唯一业务标识';
COMMENT ON COLUMN "public"."jingong_tenant"."tenant_name" IS '租户名称';
COMMENT ON COLUMN "public"."jingong_tenant"."tenant_type" IS '租户类型，如车间、工厂、集团等';
COMMENT ON COLUMN "public"."jingong_tenant"."parent_tenant_id" IS '上级租户ID，用于多级租户组织关系';
COMMENT ON COLUMN "public"."jingong_tenant"."contact_name" IS '租户联系人姓名';
COMMENT ON COLUMN "public"."jingong_tenant"."contact_phone" IS '租户联系人电话';
COMMENT ON COLUMN "public"."jingong_tenant"."address" IS '租户地址';
COMMENT ON COLUMN "public"."jingong_tenant"."status" IS '租户状态，如启用、停用等';
COMMENT ON COLUMN "public"."jingong_tenant"."create_time" IS '记录创建时间';
COMMENT ON COLUMN "public"."jingong_tenant"."update_time" IS '记录更新时间';
COMMENT ON COLUMN "public"."jingong_tenant"."expire_time" IS '租户有效期截止时间';
COMMENT ON COLUMN "public"."jingong_tenant"."max_user_count" IS '租户允许的最大用户数量';
COMMENT ON COLUMN "public"."jingong_tenant"."max_equipment_count" IS '租户允许的最大设备数量';
COMMENT ON COLUMN "public"."jingong_tenant"."config_json" IS '租户级扩展配置JSON';
COMMENT ON TABLE "public"."jingong_tenant" IS '租户';

-- ----------------------------
-- Table structure for jingong_worker_skills
-- ----------------------------
DROP TABLE IF EXISTS "public"."jingong_worker_skills";
CREATE TABLE "public"."jingong_worker_skills" (
  "id" BIGSERIAL NOT NULL,
  "worker_id" int8,
  "process_id" int8,
  "tenant_id" int8,
  "tenant_name" varchar(128) COLLATE "pg_catalog"."default",
  "create_time" timestamp(6),
  "update_time" timestamp(6)
)
;
COMMENT ON COLUMN "public"."jingong_worker_skills"."id" IS '员工技能主键ID';
COMMENT ON COLUMN "public"."jingong_worker_skills"."worker_id" IS '员工ID，对应员工表worker_id';
COMMENT ON COLUMN "public"."jingong_worker_skills"."process_id" IS '员工可执行的标准工序ID';
COMMENT ON COLUMN "public"."jingong_worker_skills"."tenant_id" IS '所属租户ID';
COMMENT ON COLUMN "public"."jingong_worker_skills"."tenant_name" IS '所属租户名称';
COMMENT ON COLUMN "public"."jingong_worker_skills"."create_time" IS '记录创建时间';
COMMENT ON COLUMN "public"."jingong_worker_skills"."update_time" IS '记录更新时间';
COMMENT ON TABLE "public"."jingong_worker_skills" IS '员工技能';

-- ----------------------------
-- Table structure for jingong_workers
-- ----------------------------
DROP TABLE IF EXISTS "public"."jingong_workers";
CREATE TABLE "public"."jingong_workers" (
  "worker_id" BIGSERIAL NOT NULL,
  "worker_code" varchar(32) COLLATE "pg_catalog"."default",
  "worker_name" varchar(32) COLLATE "pg_catalog"."default",
  "skill_count" int4,
  "is_full_skill" int2,
  "efficiency" numeric,
  "daily_scheduled_hours" int4,
  "tenant_id" int8,
  "tenant_name" varchar(128) COLLATE "pg_catalog"."default",
  "create_time" timestamp(6),
  "update_time" timestamp(6)
)
;
COMMENT ON COLUMN "public"."jingong_workers"."worker_id" IS '员工主键ID';
COMMENT ON COLUMN "public"."jingong_workers"."worker_code" IS '员工编码';
COMMENT ON COLUMN "public"."jingong_workers"."worker_name" IS '员工姓名';
COMMENT ON COLUMN "public"."jingong_workers"."skill_count" IS '员工掌握技能数量，由员工技能表统计得到';
COMMENT ON COLUMN "public"."jingong_workers"."is_full_skill" IS '是否全能工，1表示是，0表示否';
COMMENT ON COLUMN "public"."jingong_workers"."efficiency" IS '员工效率系数，用于影响实际排产时长';
COMMENT ON COLUMN "public"."jingong_workers"."daily_scheduled_hours" IS '员工每日可排产工时';
COMMENT ON COLUMN "public"."jingong_workers"."tenant_id" IS '所属租户ID';
COMMENT ON COLUMN "public"."jingong_workers"."tenant_name" IS '所属租户名称';
COMMENT ON COLUMN "public"."jingong_workers"."create_time" IS '记录创建时间';
COMMENT ON COLUMN "public"."jingong_workers"."update_time" IS '记录更新时间';
COMMENT ON TABLE "public"."jingong_workers" IS '员工';

-- ----------------------------
-- Primary Key structure for table jingong_processes
-- ----------------------------
ALTER TABLE "public"."jingong_processes" ADD CONSTRAINT "jingong_processes_pkey" PRIMARY KEY ("process_id");

-- ----------------------------
-- Indexes structure for table jingong_sales_order
-- ----------------------------
CREATE INDEX "jingong_idx_sales_order_tenant_due" ON "public"."jingong_sales_order" USING btree (
  "tenant_id" "pg_catalog"."int8_ops" ASC NULLS LAST,
  "due_time" "pg_catalog"."timestamp_ops" ASC NULLS LAST
);

-- ----------------------------
-- Primary Key structure for table jingong_sales_order
-- ----------------------------
ALTER TABLE "public"."jingong_sales_order" ADD CONSTRAINT "jingong_sales_order_pkey" PRIMARY KEY ("order_no");

-- ----------------------------
-- Primary Key structure for table jingong_system_config
-- ----------------------------
ALTER TABLE "public"."jingong_system_config" ADD CONSTRAINT "jingong_system_config_pkey" PRIMARY KEY ("config_id");

-- ----------------------------
-- Primary Key structure for table jingong_tenant
-- ----------------------------
ALTER TABLE "public"."jingong_tenant" ADD CONSTRAINT "jingong_tenant_pkey" PRIMARY KEY ("tenant_id");

-- ----------------------------
-- Indexes structure for table jingong_worker_skills
-- ----------------------------
CREATE INDEX "jingong_idx_worker_skills_process" ON "public"."jingong_worker_skills" USING btree (
  "process_id" "pg_catalog"."int8_ops" ASC NULLS LAST,
  "worker_id" "pg_catalog"."int8_ops" ASC NULLS LAST
);

-- ----------------------------
-- Primary Key structure for table jingong_worker_skills
-- ----------------------------
ALTER TABLE "public"."jingong_worker_skills" ADD CONSTRAINT "jingong_worker_skills_pkey" PRIMARY KEY ("id");

-- ----------------------------
-- Primary Key structure for table jingong_workers
-- ----------------------------
ALTER TABLE "public"."jingong_workers" ADD CONSTRAINT "jingong_workers_pkey" PRIMARY KEY ("worker_id");

-- =========================================================
-- 模拟数据生成
-- 说明：
-- 1. 计划池表生成 250 条；
-- 2. 其中 200 条 order_status = 3；
-- 3. 剩余 50 条 order_status = 1 或 2，各 25 条；
-- 4. 不生成 order_status = 4；
-- 5. 设备状态表生成 90 台设备；
-- 6. 员工表生成 80 名员工；
-- 7. 产品工序映射、设备工序映射、员工技能均与 12 道标准工序关联。
-- =========================================================

BEGIN;

SET search_path TO public;

-- =========================================================
-- 1. 租户
-- =========================================================
INSERT INTO jingong_tenant (
    tenant_id,
    tenant_code,
    tenant_name,
    tenant_type,
    parent_tenant_id,
    contact_name,
    contact_phone,
    address,
    status,
    create_time,
    update_time,
    expire_time,
    max_user_count,
    max_equipment_count,
    config_json
)
VALUES (
    1,
    'TENANT-JG-001',
    '金工一车间',
    'workshop',
    NULL,
    '张工',
    '13800000001',
    '浙江省金华市金工车间',
    'enabled',
    CURRENT_TIMESTAMP,
    CURRENT_TIMESTAMP,
    CURRENT_TIMESTAMP + INTERVAL '365 days',
    300,
    500,
    json_build_object(
        'workshop_type', 'machining',
        'schedule_mode', 'auto',
        'process_count', 12,
        'equipment_count', 90,
        'worker_count', 80
    )
);

SELECT setval(pg_get_serial_sequence('jingong_tenant', 'tenant_id'), 1, true);

-- =========================================================
-- 2. 标准工序：12 道工序
-- process_id 与产品工序映射、设备工序映射、员工技能中的工序编号保持一致。
-- =========================================================
INSERT INTO jingong_processes (
    process_id,
    process_code,
    process_name,
    std_duration,
    tenant_id,
    tenant_name,
    create_time,
    update_time
)
VALUES
(1,  'P001', '下料',     35, 1, '金工一车间', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
(2,  'P002', '车削',     55, 1, '金工一车间', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
(3,  'P003', '铣削',     60, 1, '金工一车间', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
(4,  'P004', '钻孔',     45, 1, '金工一车间', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
(5,  'P005', '攻丝',     40, 1, '金工一车间', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
(6,  'P006', '磨削',     50, 1, '金工一车间', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
(7,  'P007', '热处理',   90, 1, '金工一车间', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
(8,  'P008', '清洗',     25, 1, '金工一车间', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
(9,  'P009', '装配',     70, 1, '金工一车间', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
(10, 'P010', '调试',     50, 1, '金工一车间', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
(11, 'P011', '质检',     35, 1, '金工一车间', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
(12, 'P012', '包装入库', 30, 1, '金工一车间', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP);

SELECT setval(pg_get_serial_sequence('jingong_processes', 'process_id'), 12, true);

-- =========================================================
-- 3. 计划池表：250 条
-- 状态分布：
-- 1 未锁定：25 条
-- 2 锁定：25 条
-- 3 已进入生产计划：200 条
-- 4 已开始生产：0 条
-- 产品按 PRD001 - PRD030 循环，一个订单只对应一个产品。
-- =========================================================
INSERT INTO jingong_plan_pool (
    order_no,
    customer_short_name,
    work_order_no,
    work_order_date,
    customer_due_date,
    customer_plan,
    product_code,
    product_name,
    product_spec,
    expected_quantity,
    received_set_count,
    scheduled_quantity,
    order_remark,
    plan_remark,
    order_status,
    urgency_level,
    tenant_id,
    tenant_name,
    create_time,
    update_time
)
SELECT
    'SO' || LPAD(gs::TEXT, 6, '0') AS order_no,
    '客户' || LPAD((((gs - 1) % 35) + 1)::TEXT, 3, '0') AS customer_short_name,
    'WO' || LPAD(gs::TEXT, 6, '0') AS work_order_no,
    DATE '2026-05-01' + ((gs - 1) % 20) AS work_order_date,
    DATE '2026-05-08' + ((gs - 1) % 35) AS customer_due_date,
    '客户计划-' || LPAD((((gs - 1) % 12) + 1)::TEXT, 2, '0') AS customer_plan,
    'PRD' || LPAD((((gs - 1) % 30) + 1)::TEXT, 3, '0') AS product_code,
    '金工产品' || LPAD((((gs - 1) % 30) + 1)::TEXT, 3, '0') AS product_name,
    '规格-' || LPAD((((gs - 1) % 15) + 1)::TEXT, 2, '0') AS product_spec,
    (50 + ((gs * 7) % 260))::NUMERIC AS expected_quantity,
    CASE
        WHEN gs <= 200 THEN (10 + ((gs * 3) % 80))::NUMERIC
        ELSE 0::NUMERIC
    END AS received_set_count,
    CASE
        WHEN gs <= 200 THEN (50 + ((gs * 7) % 260))::NUMERIC
        WHEN gs <= 225 THEN 0::NUMERIC
        ELSE ROUND((50 + ((gs * 7) % 260))::NUMERIC * 0.5, 0)
    END AS scheduled_quantity,
    CASE
        WHEN gs % 19 = 0 THEN '客户要求优先交付'
        WHEN gs % 23 = 0 THEN '产品规格需现场复核'
        ELSE NULL
    END AS order_remark,
    CASE
        WHEN gs <= 200 THEN '已纳入生产计划'
        WHEN gs <= 225 THEN '待计划员锁定'
        ELSE '已锁定待进入计划'
    END AS plan_remark,
    CASE
        WHEN gs <= 200 THEN 3
        WHEN gs <= 225 THEN 1
        ELSE 2
    END::SMALLINT AS order_status,
    (((gs - 1) % 10) + 1)::SMALLINT AS urgency_level,
    1 AS tenant_id,
    '金工一车间' AS tenant_name,
    CURRENT_TIMESTAMP AS create_time,
    CURRENT_TIMESTAMP AS update_time
FROM generate_series(1, 250) AS gs;

-- =========================================================
-- 4. 销售订单表：与计划池 order_no 一一对应
-- sales_order.product 对应 plan_pool.product_code。
-- =========================================================
INSERT INTO jingong_sales_order (
    order_no,
    customer,
    product,
    quantity,
    due_time,
    priority,
    tenant_id,
    tenant_name,
    create_time,
    update_time
)
SELECT
    pp.order_no,
    pp.customer_short_name AS customer,
    pp.product_code AS product,
    pp.expected_quantity AS quantity,
    pp.customer_due_date + TIME '17:00' AS due_time,
    CASE
        WHEN pp.urgency_level >= 8 THEN 1
        WHEN pp.urgency_level >= 5 THEN 2
        ELSE 3
    END::SMALLINT AS priority,
    pp.tenant_id,
    pp.tenant_name,
    pp.create_time,
    pp.update_time
FROM jingong_plan_pool pp;

-- =========================================================
-- 5. 产品工序映射表
-- 产品 ID 与 product_code 数字部分保持一致：
-- PRD001 -> product_id = 1。
-- 每个产品生成 4 到 8 道工序，process_sort 表示加工顺序。
-- =========================================================
INSERT INTO jingong_product_process_mapping (
    product_id,
    process_no,
    process_sort,
    tenant_id,
    tenant_name,
    create_time,
    update_time
)
SELECT
    product_id,
    (((product_id + process_sort * 5 - 1) % 12) + 1)::SMALLINT AS process_no,
    process_sort,
    1 AS tenant_id,
    '金工一车间' AS tenant_name,
    CURRENT_TIMESTAMP,
    CURRENT_TIMESTAMP
FROM (
    SELECT
        p.product_id,
        s.process_sort
    FROM generate_series(1, 30) AS p(product_id)
    JOIN LATERAL generate_series(1, 4 + (p.product_id % 5)) AS s(process_sort)
        ON TRUE
) t
ORDER BY product_id, process_sort;

-- =========================================================
-- 6. 设备状态表：90 台设备
-- 设备工序映射表中的设备 ID、编码、名称与本表保持一致。
-- =========================================================
INSERT INTO jingong_equipment_status (
    equipment_id,
    equipment_code,
    equipment_name,
    status,
    default_setup_time,
    tenant_id,
    tenant_name,
    create_time,
    update_time
)
SELECT
    gs AS equipment_id,
    'EQ' || LPAD(gs::TEXT, 4, '0') AS equipment_code,
    CASE
        WHEN gs <= 12 THEN '下料设备' || LPAD(gs::TEXT, 2, '0')
        WHEN gs <= 30 THEN '车削设备' || LPAD(gs::TEXT, 2, '0')
        WHEN gs <= 45 THEN '铣削设备' || LPAD(gs::TEXT, 2, '0')
        WHEN gs <= 60 THEN '钻攻设备' || LPAD(gs::TEXT, 2, '0')
        WHEN gs <= 70 THEN '磨削设备' || LPAD(gs::TEXT, 2, '0')
        WHEN gs <= 78 THEN '热处理设备' || LPAD(gs::TEXT, 2, '0')
        WHEN gs <= 86 THEN '装调设备' || LPAD(gs::TEXT, 2, '0')
        ELSE '质检包装设备' || LPAD(gs::TEXT, 2, '0')
    END AS equipment_name,
    CASE
        WHEN gs IN (18, 44, 67) THEN '维修'
        WHEN gs IN (31, 72) THEN '关机'
        WHEN gs IN (55, 81) THEN '故障'
        WHEN gs % 11 = 0 THEN '待机'
        ELSE '开机'
    END AS status,
    CASE
        WHEN gs <= 12 THEN 10
        WHEN gs <= 30 THEN 20
        WHEN gs <= 45 THEN 25
        WHEN gs <= 60 THEN 18
        WHEN gs <= 70 THEN 22
        WHEN gs <= 78 THEN 30
        ELSE 15
    END AS default_setup_time,
    1 AS tenant_id,
    '金工一车间' AS tenant_name,
    CURRENT_TIMESTAMP,
    CURRENT_TIMESTAMP
FROM generate_series(1, 90) AS gs;

-- =========================================================
-- 7. 设备工序映射表
-- 每台设备映射 3 道可做工序。
-- available_process 与 jingong_processes.process_id 对应。
-- 注意：当前表结构中无 default_setup_time 字段，换模/准备时间保存在 jingong_equipment_status。
-- =========================================================
INSERT INTO jingong_equipment_process_mapping (
    equipment_id,
    equipment_code,
    equipment_name,
    available_process,
    tenant_id,
    tenant_name,
    create_time,
    update_time
)
SELECT
    es.equipment_id,
    es.equipment_code,
    es.equipment_name,
    (((es.equipment_id + s.seq_no * 5 - 1) % 12) + 1)::SMALLINT AS available_process,
    es.tenant_id,
    es.tenant_name,
    CURRENT_TIMESTAMP,
    CURRENT_TIMESTAMP
FROM jingong_equipment_status es
CROSS JOIN generate_series(1, 3) AS s(seq_no)
ORDER BY es.equipment_id, available_process;

-- =========================================================
-- 8. 员工表：80 人
-- skill_count 和 is_full_skill 后续由员工技能表回写。
-- =========================================================
INSERT INTO jingong_workers (
    worker_id,
    worker_code,
    worker_name,
    skill_count,
    is_full_skill,
    efficiency,
    daily_scheduled_hours,
    tenant_id,
    tenant_name,
    create_time,
    update_time
)
SELECT
    gs AS worker_id,
    'WK' || LPAD(gs::TEXT, 4, '0') AS worker_code,
    '员工' || LPAD(gs::TEXT, 4, '0') AS worker_name,
    0 AS skill_count,
    0 AS is_full_skill,
    ROUND((0.82 + ((gs % 13) * 0.025))::NUMERIC, 2) AS efficiency,
    8 AS daily_scheduled_hours,
    1 AS tenant_id,
    '金工一车间' AS tenant_name,
    CURRENT_TIMESTAMP,
    CURRENT_TIMESTAMP
FROM generate_series(1, 80) AS gs;

SELECT setval(pg_get_serial_sequence('jingong_workers', 'worker_id'), 80, true);

-- =========================================================
-- 9. 员工技能表
-- 普通员工 2 到 4 个技能；
-- 每 10 个员工设置 1 个全能工，掌握 12 道工序。
-- 当前 jingong_worker_skills 表结构没有 hourly_rate 字段，因此不插入该字段。
-- worker_skills.process_id 与 jingong_processes.process_id 对应。
-- =========================================================
INSERT INTO jingong_worker_skills (
    worker_id,
    process_id,
    tenant_id,
    tenant_name,
    create_time,
    update_time
)
SELECT
    w.worker_id,
    p.process_id,
    w.tenant_id,
    w.tenant_name,
    CURRENT_TIMESTAMP,
    CURRENT_TIMESTAMP
FROM jingong_workers w
JOIN jingong_processes p
    ON (
        w.worker_id % 10 = 0
        OR p.process_id = ((w.worker_id - 1) % 12) + 1
        OR p.process_id = ((w.worker_id + 3) % 12) + 1
        OR (w.worker_id % 4 = 0 AND p.process_id = ((w.worker_id + 6) % 12) + 1)
        OR (w.worker_id % 7 = 0 AND p.process_id = 11)
    )
ORDER BY w.worker_id, p.process_id;

UPDATE jingong_workers w
SET
    skill_count = s.skill_count,
    is_full_skill = CASE WHEN s.skill_count >= 12 THEN 1 ELSE 0 END,
    update_time = CURRENT_TIMESTAMP
FROM (
    SELECT
        worker_id,
        COUNT(*)::INT AS skill_count
    FROM jingong_worker_skills
    GROUP BY worker_id
) s
WHERE w.worker_id = s.worker_id;

SELECT setval(
    pg_get_serial_sequence('jingong_worker_skills', 'id'),
    COALESCE((SELECT MAX(id) FROM jingong_worker_skills), 1),
    true
);

-- =========================================================
-- 10. 系统配置
-- =========================================================
INSERT INTO jingong_system_config (
    config_key,
    config_value,
    description,
    tenant_id,
    tenant_name,
    create_time,
    update_time
)
VALUES
('process_count', '12', '标准工序数量', 1, '金工一车间', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
('plan_pool_count', '250', '计划池测试订单数量', 1, '金工一车间', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
('plan_pool_status_3_count', '200', '计划池中已进入生产计划状态订单数量', 1, '金工一车间', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
('equipment_count', '90', '设备数量', 1, '金工一车间', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
('worker_count', '80', '员工数量', 1, '金工一车间', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
('work_start_time', '08:00', '车间上班时间', 1, '金工一车间', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
('work_end_time', '17:00', '车间下班时间', 1, '金工一车间', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
('daily_max_work_hours', '8', '员工每日最大排产工时', 1, '金工一车间', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
('default_schedule_rule', 'due_date_urgency_process_sequence', '默认按交期、紧急程度和产品工序顺序排产', 1, '金工一车间', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
('enabled_equipment_status', '开机,待机', '允许参与排产的设备状态', 1, '金工一车间', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP);

SELECT setval(
    pg_get_serial_sequence('jingong_system_config', 'config_id'),
    COALESCE((SELECT MAX(config_id) FROM jingong_system_config), 1),
    true
);

COMMIT;

-- =========================================================
-- 数据量检查
-- =========================================================
SELECT 'jingong_tenant' AS table_name, COUNT(*) AS row_count FROM jingong_tenant
UNION ALL SELECT 'jingong_processes', COUNT(*) FROM jingong_processes
UNION ALL SELECT 'jingong_plan_pool', COUNT(*) FROM jingong_plan_pool
UNION ALL SELECT 'jingong_sales_order', COUNT(*) FROM jingong_sales_order
UNION ALL SELECT 'jingong_product_process_mapping', COUNT(*) FROM jingong_product_process_mapping
UNION ALL SELECT 'jingong_equipment_status', COUNT(*) FROM jingong_equipment_status
UNION ALL SELECT 'jingong_equipment_process_mapping', COUNT(*) FROM jingong_equipment_process_mapping
UNION ALL SELECT 'jingong_workers', COUNT(*) FROM jingong_workers
UNION ALL SELECT 'jingong_worker_skills', COUNT(*) FROM jingong_worker_skills
UNION ALL SELECT 'jingong_system_config', COUNT(*) FROM jingong_system_config
ORDER BY table_name;

-- =========================================================
-- 计划池状态检查：应为 1=25，2=25，3=200，4=0
-- =========================================================
SELECT
    order_status,
    COUNT(*) AS status_count
FROM jingong_plan_pool
GROUP BY order_status
ORDER BY order_status;

-- =========================================================
-- 关键关联检查 1：计划池与销售订单一一对应
-- =========================================================
SELECT
    pp.order_no,
    pp.product_code,
    so.product,
    pp.expected_quantity,
    so.quantity,
    pp.customer_due_date,
    so.due_time,
    pp.order_status,
    pp.urgency_level
FROM jingong_plan_pool pp
JOIN jingong_sales_order so
    ON so.order_no = pp.order_no
ORDER BY pp.plan_pool_id
LIMIT 20;

-- =========================================================
-- 关键关联检查 2：计划池产品与产品工序映射
-- PRD001 -> product_id = 1
-- =========================================================
SELECT
    pp.order_no,
    pp.product_code,
    CAST(SUBSTRING(pp.product_code FROM 4) AS BIGINT) AS product_id,
    ppm.process_no,
    p.process_name,
    ppm.process_sort
FROM jingong_plan_pool pp
JOIN jingong_product_process_mapping ppm
    ON ppm.product_id = CAST(SUBSTRING(pp.product_code FROM 4) AS BIGINT)
JOIN jingong_processes p
    ON p.process_id = ppm.process_no
ORDER BY pp.plan_pool_id, ppm.process_sort
LIMIT 40;

-- =========================================================
-- 关键关联检查 3：设备状态与设备可做工序
-- =========================================================
SELECT
    es.equipment_id,
    es.equipment_code,
    es.equipment_name,
    es.status,
    es.default_setup_time,
    epm.available_process,
    p.process_name
FROM jingong_equipment_status es
JOIN jingong_equipment_process_mapping epm
    ON epm.equipment_id = es.equipment_id
JOIN jingong_processes p
    ON p.process_id = epm.available_process
ORDER BY es.equipment_id, epm.available_process
LIMIT 40;

-- =========================================================
-- 关键关联检查 4：员工技能与标准工序
-- 当前 jingong_worker_skills 表无 hourly_rate 字段，因此不查询该字段。
-- =========================================================
SELECT
    w.worker_id,
    w.worker_code,
    w.worker_name,
    w.skill_count,
    w.is_full_skill,
    ws.process_id,
    p.process_name
FROM jingong_workers w
JOIN jingong_worker_skills ws
    ON ws.worker_id = w.worker_id
JOIN jingong_processes p
    ON p.process_id = ws.process_id
ORDER BY w.worker_id, ws.process_id
LIMIT 40;
