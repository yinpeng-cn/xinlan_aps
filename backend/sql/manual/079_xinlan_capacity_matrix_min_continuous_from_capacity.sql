-- 079_xinlan_capacity_matrix_min_continuous_from_capacity.sql
-- 最小连续量改为「按机台自己的真实产能算出来」（2026-11-07 用户拍板）
--
-- 口径：最小连续量 = 该机台有效产能 × 一个班次（12 小时） ÷ 24
--       有效产能 = COALESCE(实际产能, 标准产能) × 映射效率系数
--       结果向上不超单批上限（一缸 / 一轴米数），保证 min <= max。
--   班次时长来源：车间日历在用的「两班制」模板 SHIFT-02
--   （白班 08:00—20:00、夜班 20:00—08:00，各 12 小时；public.xinlan_resource_calendar
--     有 1,457 行显式绑定该模板）。
--   只改 OP-101 片染 / OP-102 束染 / OP-001 织造；分经 OP-107、浆纱 OP-108 保持 047 的
--   数据反算值（min = max）不动。
--
-- 结果（2026-11-07 试算，逐台见 4.2）：
--   片染 P1 2,790 / P2 2,609 / P3 3,410 / P4–P8 6,773（12h 产量超一缸，被上限钳住）
--   束染 S1 6,400 / S2 4,168
--   织造 630 ~ 1,105（按各机台车速，7 档）
--   量级与高保真原型（片染 4,200–5,000、织造 1,000–1,400）同量级，但不是抄原型数值。
--
-- 前身：078 的「按工序固定值 2,000 / 2,000 / 1,200」已被本文件取代；
--       076/077/内联 99 里的同一段规则同步改为本口径，否则每 10 分钟一趟同步会回滚。
--
-- 幂等：UPDATE 带 IS DISTINCT FROM 守卫，重放 0 行。
-- 备份：public.bak_prm_minbatch_079（首次执行前的值）

BEGIN;

CREATE TABLE IF NOT EXISTS public.bak_prm_minbatch_079 (
    id             bigint PRIMARY KEY,
    resource_code  varchar(64),
    min_batch_qty  numeric(18,4),
    bak_at         timestamptz NOT NULL DEFAULT now()
);

INSERT INTO public.bak_prm_minbatch_079 (id, resource_code, min_batch_qty)
SELECT r.id, r.resource_code, r.min_batch_qty
  FROM public.xinlan_product_resource_mapping r
  JOIN public.xinlan_operation o ON o.id = r.operation_id
  JOIN public.xinlan_machine m ON m.tenant_id = r.tenant_id AND m.machine_code = r.resource_code
 WHERE r.tenant_id = '1'
   AND r.status = 'ACTIVE'
   AND r.resource_type = 'MACHINE'
   AND o.operation_code IN ('OP-101', 'OP-102', 'OP-001')
   AND COALESCE(m.actual_capacity, m.batch_capacity) IS NOT NULL
ON CONFLICT (id) DO NOTHING;

UPDATE public.xinlan_product_resource_mapping r
   SET min_batch_qty = LEAST(
           round(COALESCE(m.actual_capacity, m.batch_capacity) * COALESCE(r.efficiency_factor, 1) / 2.0, 0),
           COALESCE(r.max_batch_qty,
                    round(COALESCE(m.actual_capacity, m.batch_capacity) * COALESCE(r.efficiency_factor, 1) / 2.0, 0))),
       updated_time = CURRENT_TIMESTAMP
  FROM public.xinlan_operation o,
       public.xinlan_machine m
 WHERE r.operation_id = o.id
   AND m.tenant_id = r.tenant_id
   AND m.machine_code = r.resource_code
   AND o.operation_code IN ('OP-101', 'OP-102', 'OP-001')
   AND COALESCE(m.actual_capacity, m.batch_capacity) IS NOT NULL
   AND r.tenant_id = '1'
   AND r.status = 'ACTIVE'
   AND r.resource_type = 'MACHINE'
   AND r.min_batch_qty IS DISTINCT FROM LEAST(
           round(COALESCE(m.actual_capacity, m.batch_capacity) * COALESCE(r.efficiency_factor, 1) / 2.0, 0),
           COALESCE(r.max_batch_qty,
                    round(COALESCE(m.actual_capacity, m.batch_capacity) * COALESCE(r.efficiency_factor, 1) / 2.0, 0)));

COMMIT;

-- ----------------------------------------------------------------------------
-- 4. 复核
-- ----------------------------------------------------------------------------
-- 4.1 min <= max 违例数（期望 0）
SELECT count(*) AS min_gt_max
  FROM public.xinlan_product_resource_mapping
 WHERE tenant_id = '1' AND status = 'ACTIVE' AND resource_type = 'MACHINE'
   AND min_batch_qty IS NOT NULL AND max_batch_qty IS NOT NULL
   AND min_batch_qty > max_batch_qty;

-- 4.2 逐台看算出来的值（期望每个 resource_code 一个值）
SELECT o.operation_code, r.resource_code,
       min(m.actual_capacity)  AS actual_capacity,
       min(r.max_batch_qty)    AS max_batch_qty,
       min(r.min_batch_qty)    AS min_batch_qty,
       count(*)                AS rows,
       count(DISTINCT r.min_batch_qty) AS distinct_min
  FROM public.xinlan_product_resource_mapping r
  JOIN public.xinlan_operation o ON o.id = r.operation_id
  LEFT JOIN public.xinlan_machine m ON m.tenant_id = r.tenant_id AND m.machine_code = r.resource_code
 WHERE r.tenant_id = '1' AND r.status = 'ACTIVE' AND r.resource_type = 'MACHINE'
   AND o.operation_code IN ('OP-101', 'OP-102', 'OP-001')
 GROUP BY o.operation_code, r.resource_code
 ORDER BY o.operation_code, r.resource_code;

-- ----------------------------------------------------------------------------
-- 回滚（按需取消注释）
-- ----------------------------------------------------------------------------
-- UPDATE public.xinlan_product_resource_mapping r
--    SET min_batch_qty = b.min_batch_qty,
--        updated_time = CURRENT_TIMESTAMP
--   FROM public.bak_prm_minbatch_079 b
--  WHERE r.id = b.id;
