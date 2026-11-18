-- ============================================================================
-- 鑫兰辅助排程 · 031：织轴台账补齐 ERP 档案字段（源 ERPUSER.X_ZHIZAOZHIZHOUGUANLI）
-- 目标库：xinlan_auxiliary_schedule
--
-- 背景：织轴库源表 25 列，迁移脚本当年只取了 7 列（条码/轴类/规格/长度/货架库位/
--       出入库状态/坯布门幅），其余 12 列在 Oracle 里 82/82 全有值却没下来，
--       于是页面「绑定车间」长期是「未指定车间」、「轴型」拿不到门幅、
--       「当前订单/批次」只有排产写过的行才有值。
--
-- 本次补齐（三处结构一次对齐，照 029_xinlan_original_order_person_fields.sql 的做法）：
--   stg.stg_raw_x_zhizaozhizhouguanli    8 列 ← Oracle 原生列
--   stg.stg_clean_beam                  11 列 ← 清洗层（列集合须与 public 完全一致）
--   public.xinlan_beam                  11 列
--   （test.* 镜像层已于 2026-09-20 退役，不再同步）
--
-- 口径：
--   · 织造单位「一分厂 / 二分厂(未来工厂) / 三分厂」→ workshop_id，即页面「绑定车间」
--   · 坯布门幅 PEIBUMENFU → width（列早已存在，此前因 raw 缺该列一直取到 NULL）
--   · 新增 11 列走 ERP 权威：不在 21_load_public.sql 的 beam xcmp 里，每次同步都刷新
--   · workshop_id 仍归织轴管理页维护（仍在 xcmp），故末尾做一次性条件回填
--   · 运行时占用列（当前织机/当前批次/预计·实际了机/回库）一律不碰，由排产与 MES 写
--
-- 幂等：全部 IF NOT EXISTS / 条件回填，可重跑。
-- 执行：Navicat 或 psql，库 = xinlan_auxiliary_schedule。
--       末尾回填段需在「抽取 + 清洗 15」之后跑；在此之前执行是无害 no-op。
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1. 暂存层：stg_raw 补 Oracle 源列（01 / 04 已同步更新，此处只补库里已存在的表）
-- ----------------------------------------------------------------------------
ALTER TABLE stg.stg_raw_x_zhizaozhizhouguanli
    ADD COLUMN IF NOT EXISTS peibumenfu   varchar(20),    -- 坯布门幅 cm
    ADD COLUMN IF NOT EXISTS zhizaodanwei varchar(50),    -- 织造单位（分厂）
    ADD COLUMN IF NOT EXISTS zongjing     numeric(18,4),  -- 总经
    ADD COLUMN IF NOT EXISTS po           varchar(120),   -- 订单号
    ADD COLUMN IF NOT EXISTS pono         varchar(300),   -- 合同号
    ADD COLUMN IF NOT EXISTS item         varchar(20),    -- 产品号
    ADD COLUMN IF NOT EXISTS yewuyuan     varchar(60),    -- 业务员
    ADD COLUMN IF NOT EXISTS memo         varchar(200);   -- 备注

-- ----------------------------------------------------------------------------
-- 2. 清洗层：stg_clean_beam 补 11 列
--    ⚠ 21_load_public.sql 会逐表比对 stg_clean 与 public 的列集合，差一列整表跳过回写
-- ----------------------------------------------------------------------------
ALTER TABLE stg.stg_clean_beam
    ADD COLUMN IF NOT EXISTS beam_no              varchar(50),    -- 织轴号
    ADD COLUMN IF NOT EXISTS dye_lot_no           varchar(50),    -- 缸号
    ADD COLUMN IF NOT EXISTS total_warp_ends      integer,        -- 总经
    ADD COLUMN IF NOT EXISTS dye_type             varchar(20),    -- 染色类型（片染/束染）
    ADD COLUMN IF NOT EXISTS business_person_name varchar(60),    -- 业务员
    ADD COLUMN IF NOT EXISTS source_order_no      varchar(120),   -- 织轴来源订单（ERP，非排产占用订单）
    ADD COLUMN IF NOT EXISTS contract_no          varchar(300),   -- 合同号
    ADD COLUMN IF NOT EXISTS product_no           varchar(20),    -- 产品号
    ADD COLUMN IF NOT EXISTS inbound_at           timestamptz,    -- 入库时间
    ADD COLUMN IF NOT EXISTS outbound_at          timestamptz,    -- 出库时间
    ADD COLUMN IF NOT EXISTS remark               varchar(200);   -- 备注

-- ----------------------------------------------------------------------------
-- 3. 业务层：public.xinlan_beam 补同样 11 列
-- ----------------------------------------------------------------------------
ALTER TABLE public.xinlan_beam
    ADD COLUMN IF NOT EXISTS beam_no              varchar(50),
    ADD COLUMN IF NOT EXISTS dye_lot_no           varchar(50),
    ADD COLUMN IF NOT EXISTS total_warp_ends      integer,
    ADD COLUMN IF NOT EXISTS dye_type             varchar(20),
    ADD COLUMN IF NOT EXISTS business_person_name varchar(60),
    ADD COLUMN IF NOT EXISTS source_order_no      varchar(120),
    ADD COLUMN IF NOT EXISTS contract_no          varchar(300),
    ADD COLUMN IF NOT EXISTS product_no           varchar(20),
    ADD COLUMN IF NOT EXISTS inbound_at           timestamptz,
    ADD COLUMN IF NOT EXISTS outbound_at          timestamptz,
    ADD COLUMN IF NOT EXISTS remark               varchar(200);

COMMENT ON COLUMN public.xinlan_beam.beam_no              IS '织轴号 ← ERP X_ZHIZAOZHIZHOUGUANLI.ZHIZHOUHAO';
COMMENT ON COLUMN public.xinlan_beam.dye_lot_no           IS '缸号 ← ERP X_ZHIZAOZHIZHOUGUANLI.GANGHAO';
COMMENT ON COLUMN public.xinlan_beam.total_warp_ends      IS '总经 ← ERP X_ZHIZAOZHIZHOUGUANLI.ZONGJING';
COMMENT ON COLUMN public.xinlan_beam.dye_type             IS '染色类型（片染/束染）← ERP X_ZHIZAOZHIZHOUGUANLI.TYPE';
COMMENT ON COLUMN public.xinlan_beam.business_person_name IS '业务员 ← ERP X_ZHIZAOZHIZHOUGUANLI.YEWUYUAN';
COMMENT ON COLUMN public.xinlan_beam.source_order_no      IS '织轴来源订单 ← ERP X_ZHIZAOZHIZHOUGUANLI.PO（历史单号，非当前占用订单）';
COMMENT ON COLUMN public.xinlan_beam.contract_no          IS '合同号 ← ERP X_ZHIZAOZHIZHOUGUANLI.PONO';
COMMENT ON COLUMN public.xinlan_beam.product_no           IS '产品号 ← ERP X_ZHIZAOZHIZHOUGUANLI.ITEM';
COMMENT ON COLUMN public.xinlan_beam.inbound_at           IS '入库时间 ← ERP X_ZHIZAOZHIZHOUGUANLI.RUKUSHIJIAN';
COMMENT ON COLUMN public.xinlan_beam.outbound_at          IS '出库时间 ← ERP X_ZHIZAOZHIZHOUGUANLI.CHUKUSHIJIAN';
COMMENT ON COLUMN public.xinlan_beam.remark               IS '备注 ← ERP X_ZHIZAOZHIZHOUGUANLI.MEMO';
COMMENT ON COLUMN public.xinlan_beam.width                IS '坯布门幅(cm) ← ERP X_ZHIZAOZHIZHOUGUANLI.PEIBUMENFU';
COMMENT ON COLUMN public.xinlan_beam.workshop_id          IS '绑定车间：ERP 织造单位映射的织造分厂；页面可人工调整';

-- ----------------------------------------------------------------------------
-- 4. 一次性回填：绑定车间
--    workshop_id 仍在 21 的 xcmp 里（归页面维护），所以 ERP 已有值只补一次空值行，
--    不覆盖页面手工改过的绑定。插入新轴时清洗层仍会带上车间，无需再回填。
-- ----------------------------------------------------------------------------
UPDATE public.xinlan_beam b
   SET workshop_id = w.id,
       updated_time = now(),
       version = coalesce(b.version, 0) + 1
  FROM stg.stg_clean_beam c
  JOIN stg.stg_clean_workshop cw ON cw.id = c.workshop_id
  JOIN public.xinlan_workshop w  ON w.workshop_name = cw.workshop_name
                                AND w.tenant_id = c.tenant_id
 WHERE b.beam_code = c.beam_code
   AND b.tenant_id = c.tenant_id
   AND b.workshop_id IS NULL;

-- ----------------------------------------------------------------------------
-- 5. 复核（只读）
-- ----------------------------------------------------------------------------
SELECT count(*)                                                        AS 织轴总数,
       count(workshop_id)                                              AS 有绑定车间,
       count(width)                                                    AS 有坯布门幅,
       count(beam_no)                                                  AS 有织轴号,
       count(dye_lot_no)                                               AS 有缸号,
       count(total_warp_ends)                                          AS 有总经,
       count(dye_type)                                                 AS 有染色类型,
       count(business_person_name)                                      AS 有业务员,
       count(source_order_no)                                          AS 有来源订单,
       count(contract_no)                                              AS 有合同,
       count(product_no)                                               AS 有产品号,
       count(inbound_at)                                               AS 有入库时间,
       count(outbound_at)                                              AS 有出库时间,
       count(remark)                                                   AS 有备注,
       count(current_machine_id)                                       AS 有当前织机_应为0,
       count(current_batch_id)                                         AS 有当前批次_应为0
  FROM public.xinlan_beam;
