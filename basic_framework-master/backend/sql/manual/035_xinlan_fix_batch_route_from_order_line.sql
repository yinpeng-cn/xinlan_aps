-- ============================================================================
-- 035_xinlan_fix_batch_route_from_order_line.sql
--
-- 把生产批次的工艺路线从错误的 533 改回各订单自己的路线，并补齐缺失的技术绑定。
--
-- ⚠⚠⚠ 本轮未执行 ⚠⚠⚠
-- 本文件只是待审方案。所有 UPDATE / INSERT / 建备份表 都不涉及任何自动执行，
-- 需人工在 Navicat 里跑，跑前务必先看第 0 节的预览结果。
-- 与 99_all_in_one.sql 不同，本文件内部没有任何 COMMIT;（结尾的 COMMIT/ROLLBACK 是注释掉的），
-- 所以开头的 BEGIN; 有效：可以整份跑进一个事务，看第 4 节自检通过再手工 COMMIT。
-- 演练用的 test schema 已在 09-21 退役（现名 test_retired_20260921），
-- 本文件改用「先只读预览 + 先落备份表 + 带旧值守卫的 WHERE」三重兜底代替沙箱。
--
-- 背景（全部为 2026-09-23 实库直查结论）
--   1. flows (4).json 节点 2087f6fba1d8b8e0「批量 UPSERT 本地四张表」插批次时，
--      路线取号写的是无 ORDER BY 的
--        (SELECT id FROM xinlan_process_route WHERE tenant_id = :tenant AND status = 'ACTIVE' LIMIT 1)
--      → 恒返回最小 id 的 ACTIVE 路线 533（MW261972-XF12090FB-DH），对所有订单一样。
--      533 在 xinlan_process_operation 里只有 1 道工序（OP-101 片染）。
--      已在本仓库改好（见 flows (4).json，备份 flows (4).json.bak_before_route_fix_20260923）；
--      本文件处理改之前已经落库的那 7 行存量。
--   2. 现有 7 个批次（id 89-95）全部 route_id = 533。
--   3. xinlan_production_order_process_binding 的 20 行全部挂在已删除的
--      order_id 43-62 上，当前 5 张订单（id 63-67）一条绑定都没有。
--
-- 影响范围（逐表）
--   public.xinlan_production_batch                  改 7 行的 route_id
--   public.xinlan_production_order_process_binding  插 ≤5 行（当前 5 单各一条）
--   只读不动：xinlan_process_route / _operation / _product_scheduling_parameter /
--             _product_resource_mapping / _sales_order* / _production_order
--
-- 本文件明确不做的事
--   · 不补 xinlan_product_resource_mapping.max_batch_qty（320 行全 NULL，
--     Oracle 侧无对应档案列，取值必须问工厂；只能先在页面手填单批上限）。
--   · 不重建缺失的 6 张生产订单（MW261991/92/93/95/96/97-01）。那是 09-23 清空后
--     拆单只回补了 5 单造成的，应在本文件执行、流程补丁上传之后，重跑一次拆单
--     让修好的流程自己生成，而不是手写 INSERT。
--   · 不改历史排产方案。plan 170/171/173/179 与其 6 个任务的 process_operation_id=886
--     是按 533 生成的，改完路线后必须在页面上撤销并重新排产，不能用 SQL 拼。
--   · 不动 14 条 TP/SP 打样单 —— 它们按新逻辑也定位不到路线（库里没有对应工艺路线）。
-- ============================================================================


BEGIN;

-- ----------------------------------------------------------------------------
-- 0. 只读预览：先看要改成什么，确认无误再往下
--    预期（2026-09-23 实测）：
--      MW261998-01 → 560(7步)   MW261999-01 → 561(7步)
--      MW261990-01 → 540(7步)   MW261994-01 → 544(7步)
--      MW261983-01 → 539(1步)   ← 注意：XF41314FB 库里就只有这一条 1 步路线，
--                                   改完仍然是单工序链，这是缺档案不是本文件的缺陷
-- ----------------------------------------------------------------------------
SELECT po.production_order_no,
       b.id AS batch_id,
       b.batch_no,
       b.route_id AS route_id_old,
       rt_old.route_code AS route_code_old,
       (SELECT count(*) FROM public.xinlan_process_operation ps
         WHERE ps.tenant_id = '1' AND ps.route_id = b.route_id) AS steps_old,
       rp.route_id AS route_id_new,
       rt_new.route_code AS route_code_new,
       (SELECT count(*) FROM public.xinlan_process_operation ps
         WHERE ps.tenant_id = '1' AND ps.route_id = rp.route_id) AS steps_new
FROM public.xinlan_production_order po
JOIN public.xinlan_production_batch b
  ON b.tenant_id = po.tenant_id AND b.production_order_id = po.id
LEFT JOIN public.xinlan_process_route rt_old ON rt_old.tenant_id = b.tenant_id AND rt_old.id = b.route_id
LEFT JOIN LATERAL (
    -- 与修好后的拆单流程逐字一致的取值逻辑（同产品优先，其次销售单号前缀）。
    SELECT rt.id AS route_id
    FROM public.xinlan_process_route rt
    JOIN public.xinlan_sales_order_line sl
      ON sl.tenant_id = rt.tenant_id AND sl.id = po.sales_order_line_id
    JOIN public.xinlan_sales_order s
      ON s.tenant_id = sl.tenant_id AND s.id = sl.sales_order_id
    WHERE rt.tenant_id = po.tenant_id
      AND rt.status = 'ACTIVE'
      AND (rt.product_id = sl.product_id OR rt.route_code LIKE s.sales_order_no || '-%')
    ORDER BY (rt.product_id = sl.product_id) DESC NULLS LAST,
             (rt.route_code LIKE s.sales_order_no || '-%') DESC NULLS LAST,
             rt.route_version DESC NULLS LAST,
             rt.id
    LIMIT 1
) rp ON true
-- rt_new 必须排在 rp 之后：LATERAL 的别名不能被前面的 JOIN 引用。
LEFT JOIN public.xinlan_process_route rt_new ON rt_new.tenant_id = '1' AND rt_new.id = rp.route_id
WHERE po.tenant_id = '1'
  AND b.status IN ('MATERIAL_WAIT', 'READY')   -- 已正式排产的批次不动
ORDER BY po.id, b.id;


-- ----------------------------------------------------------------------------
-- 1. 备份：只备份要改的那 7 行，改完立刻校验非空才能继续
-- ----------------------------------------------------------------------------
DROP TABLE IF EXISTS public.xinlan_bak_035_batch_route_20260923;
CREATE TABLE public.xinlan_bak_035_batch_route_20260923 AS
SELECT id, tenant_id, batch_no, production_order_id, route_id, quantity, status, version
FROM public.xinlan_production_batch
WHERE tenant_id = '1' AND route_id = 533
  AND status IN ('MATERIAL_WAIT', 'READY');

-- 【必须看到 7 才能继续】
SELECT count(*) AS bak_rows_should_be_7
FROM public.xinlan_bak_035_batch_route_20260923;

-- 绑定表本轮只插不改（第 3 段用 remark 标记，回滚按标记删），
-- 所以不建空备份表占位；要连历史 20 条孤儿行一起留档，再手工补一句
-- CREATE TABLE public.xinlan_bak_035_binding_20260923 AS
-- SELECT * FROM public.xinlan_production_order_process_binding;


-- ----------------------------------------------------------------------------
-- 2. 修批次路线
--    WHERE 里带 route_id = 533 的守卫，重复执行不会覆盖已经改对的行。
-- ----------------------------------------------------------------------------
WITH resolved AS (
    SELECT b.id AS batch_id,
           rp.route_id AS new_route_id
    FROM public.xinlan_production_order po
    JOIN public.xinlan_production_batch b
      ON b.tenant_id = po.tenant_id AND b.production_order_id = po.id
    LEFT JOIN LATERAL (
        SELECT rt.id AS route_id
        FROM public.xinlan_process_route rt
        JOIN public.xinlan_sales_order_line sl
          ON sl.tenant_id = rt.tenant_id AND sl.id = po.sales_order_line_id
        JOIN public.xinlan_sales_order s
          ON s.tenant_id = sl.tenant_id AND s.id = sl.sales_order_id
        WHERE rt.tenant_id = po.tenant_id
          AND rt.status = 'ACTIVE'
          AND (rt.product_id = sl.product_id OR rt.route_code LIKE s.sales_order_no || '-%')
        ORDER BY (rt.product_id = sl.product_id) DESC NULLS LAST,
                 (rt.route_code LIKE s.sales_order_no || '-%') DESC NULLS LAST,
                 rt.route_version DESC NULLS LAST,
                 rt.id
        LIMIT 1
    ) rp ON true
    WHERE po.tenant_id = '1'
      AND b.route_id = 533
      AND b.status IN ('MATERIAL_WAIT', 'READY')
      AND rp.route_id IS NOT NULL
)
UPDATE public.xinlan_production_batch b
SET route_id     = r.new_route_id,
    version      = COALESCE(b.version, 0) + 1,
    updated_time = NOW(),
    updated_id   = 1
FROM resolved r
WHERE b.id = r.batch_id;
-- 预期 UPDATE 7 rows（若 539 那条不想改就是 6，看第 0 节预览决定）


-- ----------------------------------------------------------------------------
-- 3. 补当前 5 张订单缺失的技术绑定
--    路线直接取批次表（第 2 段已改对）。用 NOT EXISTS 做幂等，不依赖约束名。
--    route_version / technical_owner_name / bound_at 是 NOT NULL 且无默认值，
--    必须显式给，取值口径沿用既有 20 行（V1 / 待技术部登记）。
-- ----------------------------------------------------------------------------
SELECT setval(
    pg_get_serial_sequence('public.xinlan_production_order_process_binding', 'id'),
    (SELECT MAX(id) FROM public.xinlan_production_order_process_binding), true);

INSERT INTO public.xinlan_production_order_process_binding (
    tenant_id, tenant_name, production_order_id, route_id, route_version,
    technical_owner_name, bound_at, status, remark,
    created_time, updated_time, created_id, updated_id, version
)
SELECT po.tenant_id, po.tenant_name, po.id, rt.id,
       COALESCE(rt.route_version, 'V1'),
       '待技术部登记', NOW(), 'ACTIVE',
       '035 手工补登记：路线取自修好的批次 route_id',
       NOW(), NOW(), 1, 1, 1
FROM public.xinlan_production_order po
JOIN public.xinlan_production_batch b
  ON b.tenant_id = po.tenant_id AND b.production_order_id = po.id
 AND b.id = (SELECT min(b2.id) FROM public.xinlan_production_batch b2
             WHERE b2.tenant_id = po.tenant_id
               AND b2.production_order_id = po.id)
JOIN public.xinlan_process_route rt
  ON rt.tenant_id = b.tenant_id AND rt.id = b.route_id AND rt.status = 'ACTIVE'
WHERE po.tenant_id = '1'
  AND b.route_id IS NOT NULL
  AND NOT EXISTS (
        SELECT 1 FROM public.xinlan_production_order_process_binding ex
        WHERE ex.tenant_id = po.tenant_id
          AND ex.production_order_id = po.id
      );
-- 预期 INSERT 0 5（MW261983-01 拿到 539 也会插，那条路线虽只有 1 步但确实是它自己的）


-- ----------------------------------------------------------------------------
-- 4. 修完自检
-- ----------------------------------------------------------------------------
SELECT po.production_order_no, b.batch_no, b.route_id, rt.route_code,
       (SELECT count(*) FROM public.xinlan_process_operation ps
         WHERE ps.tenant_id = b.tenant_id AND ps.route_id = b.route_id) AS steps
FROM public.xinlan_production_order po
JOIN public.xinlan_production_batch b
  ON b.tenant_id = po.tenant_id AND b.production_order_id = po.id
LEFT JOIN public.xinlan_process_route rt ON rt.tenant_id = b.tenant_id AND rt.id = b.route_id
WHERE po.tenant_id = '1'
ORDER BY po.id, b.id;
-- 期望（按 po.id, b.id 排序，7 个批次）：
--   MW261998-01/89 → 560 步7；MW261983-01/90、91 → 539 步1；MW261999-01/92 → 561 步7；
--   MW261990-01/93 → 540 步7；MW261994-01/94、95 → 544 步7。
--   即 steps 依次 7 / 1 / 1 / 7 / 7 / 7 / 7，且没有任何一行 route_id=533。

SELECT count(*) AS still_on_533_should_be_0
FROM public.xinlan_production_batch
WHERE tenant_id = '1' AND route_id = 533;

-- 排产参数是否终于能按「产品 + 批次路线」命中
SELECT po.production_order_no,
       (SELECT x.dye_mode FROM public.xinlan_product_scheduling_parameter x
         WHERE x.tenant_id = po.tenant_id
           AND x.product_id = sl.product_id
           AND x.route_id = b.route_id AND x.status = 'ACTIVE'
         ORDER BY x.effective_from DESC, x.id DESC LIMIT 1) AS dye_mode_now
FROM public.xinlan_production_order po
JOIN public.xinlan_sales_order_line sl
  ON sl.tenant_id = po.tenant_id AND sl.id = po.sales_order_line_id
JOIN public.xinlan_production_batch b
  ON b.tenant_id = po.tenant_id AND b.production_order_id = po.id AND b.id = (
       SELECT min(b2.id) FROM public.xinlan_production_batch b2
       WHERE b2.tenant_id = po.tenant_id AND b2.production_order_id = po.id)
ORDER BY po.id;
-- 期望：MW261998-01/MW261999-01 → 束染；MW261990/994-01 → 片染；MW261983-01 → NULL（无 psp）


-- 确认全部段落无误后再提交；任何一段不对就 ROLLBACK
-- COMMIT;
-- ROLLBACK;


-- ---------------------------------------------------------------------------
-- 回滚方式（针对上面 2、3 两段已经 COMMIT 的情况）
--
--   -- 批次路线还原
--   UPDATE public.xinlan_production_batch b
--   SET route_id = k.route_id, version = COALESCE(b.version,0) + 1,
--       updated_time = NOW(), updated_id = 1
--   FROM public.xinlan_bak_035_batch_route_20260923 k
--   WHERE b.id = k.id;
--
--   -- 技术绑定回滚：第 3 段插入的行全部带 remark 标记，按标记精确删除，
--   --   不会碰到那 20 条历史孤儿行，也不会碰到页面自己登记的绑定。
--   DELETE FROM public.xinlan_production_order_process_binding
--   WHERE tenant_id = '1'
--     AND remark = '035 手工补登记：路线取自修好的批次 route_id';
--
--   -- 备份表保留到工厂确认后再删：
--   -- DROP TABLE IF EXISTS public.xinlan_bak_035_batch_route_20260923;
-- ---------------------------------------------------------------------------
