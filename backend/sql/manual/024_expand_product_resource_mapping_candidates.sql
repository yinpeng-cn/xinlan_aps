-- 扩展产品工序的候选设备映射。
--
-- 业务规则：
-- 1. 一条记录表示“一个产品 + 一道工序 + 一台候选设备”。
-- 2. 候选设备按当前映射中已经确认的 operation_id -> machine_type 关系补齐，
--    不把设备无条件绑定到所有工序。
-- 3. 设备能力映射保留停机/维护设备；排产服务会另外按设备状态、日历和故障记录过滤。
-- 4. 每个产品和工序只保留一台可用设备为 PREFERRED，其余合格设备为 ALLOWED。
-- 5. 不删除排产任务和资源锁定记录；脚本只修改产品设备能力映射。

BEGIN;

-- 先保留本次修改前的租户 1 映射，便于审计和回滚核对。
CREATE TABLE IF NOT EXISTS public.xinlan_product_resource_mapping_backup_20260825
AS
SELECT *
FROM public.xinlan_product_resource_mapping
WHERE tenant_id = '1';

-- 对所有启用路线中的产品工序，补齐同工序类型的真实设备。
-- operation_id 与 machine_type 的对应关系来自当前已有映射和设备主表，
-- 因此不会凭空创建新的工序能力关系。
WITH active_product_operations AS (
    SELECT DISTINCT
        route.tenant_id,
        route.tenant_name,
        route.product_id,
        step.operation_id
    FROM public.xinlan_process_route AS route
    JOIN public.xinlan_process_operation AS step
      ON step.tenant_id = route.tenant_id
     AND step.route_id = route.id
     AND step.status = 'ACTIVE'
    WHERE route.tenant_id = '1'
      AND route.status = 'ACTIVE'
), operation_machine_types AS (
    SELECT DISTINCT
        mapping.operation_id,
        machine.machine_type
    FROM public.xinlan_product_resource_mapping AS mapping
    JOIN public.xinlan_machine AS machine
      ON machine.tenant_id = mapping.tenant_id
     AND machine.machine_code = mapping.resource_code
    WHERE mapping.tenant_id = '1'
      AND mapping.resource_type = 'MACHINE'
      AND mapping.status = 'ACTIVE'
), candidate_rows AS (
    SELECT
        pair.tenant_id,
        pair.tenant_name,
        pair.product_id,
        pair.operation_id,
        machine.machine_code,
        COALESCE(defaults.efficiency_factor, 1.0::numeric) AS efficiency_factor,
        defaults.min_batch_qty,
        defaults.max_batch_qty
    FROM active_product_operations AS pair
    JOIN operation_machine_types AS type_map
      ON type_map.operation_id = pair.operation_id
    JOIN public.xinlan_machine AS machine
      ON machine.tenant_id = pair.tenant_id
     AND machine.machine_type = type_map.machine_type
    LEFT JOIN LATERAL (
        SELECT
            mapping.efficiency_factor,
            mapping.min_batch_qty,
            mapping.max_batch_qty
        FROM public.xinlan_product_resource_mapping AS mapping
        WHERE mapping.tenant_id = pair.tenant_id
          AND mapping.product_id = pair.product_id
          AND mapping.operation_id = pair.operation_id
          AND mapping.resource_type = 'MACHINE'
          AND mapping.status = 'ACTIVE'
        ORDER BY mapping.id
        LIMIT 1
    ) AS defaults ON TRUE
)
INSERT INTO public.xinlan_product_resource_mapping (
    tenant_id,
    tenant_name,
    product_id,
    operation_id,
    resource_type,
    resource_code,
    mapping_type,
    efficiency_factor,
    min_batch_qty,
    max_batch_qty,
    effective_from,
    effective_to,
    status,
    created_time,
    updated_time,
    version
)
SELECT
    candidate.tenant_id,
    candidate.tenant_name,
    candidate.product_id,
    candidate.operation_id,
    'MACHINE',
    candidate.machine_code,
    'ALLOWED',
    candidate.efficiency_factor,
    candidate.min_batch_qty,
    candidate.max_batch_qty,
    now(),
    NULL,
    'ACTIVE',
    now(),
    now(),
    1
FROM candidate_rows AS candidate
WHERE NOT EXISTS (
    SELECT 1
    FROM public.xinlan_product_resource_mapping AS existing
    WHERE existing.tenant_id = candidate.tenant_id
      AND existing.product_id = candidate.product_id
      AND existing.operation_id = candidate.operation_id
      AND existing.resource_type = 'MACHINE'
      AND existing.resource_code = candidate.machine_code
);

-- 统一首选设备：优先选择当前可用、原来已标记首选、优先级较高的设备。
-- 故障或维护设备不会继续作为唯一首选，但仍保留为 ALLOWED 候选。
WITH ranked_mappings AS (
    SELECT
        mapping.id,
        ROW_NUMBER() OVER (
            PARTITION BY mapping.product_id, mapping.operation_id
            ORDER BY
                CASE WHEN machine.status = 'AVAILABLE' THEN 0 ELSE 1 END,
                CASE WHEN mapping.mapping_type = 'PREFERRED' THEN 0 ELSE 1 END,
                COALESCE(machine.priority_no, 999999),
                machine.id,
                mapping.id
        ) AS rank_no
    FROM public.xinlan_product_resource_mapping AS mapping
    JOIN public.xinlan_machine AS machine
      ON machine.tenant_id = mapping.tenant_id
     AND machine.machine_code = mapping.resource_code
    WHERE mapping.tenant_id = '1'
      AND mapping.resource_type = 'MACHINE'
      AND mapping.status = 'ACTIVE'
)
UPDATE public.xinlan_product_resource_mapping AS mapping
SET
    mapping_type = CASE
        WHEN ranked.rank_no = 1 THEN 'PREFERRED'
        ELSE 'ALLOWED'
    END,
    updated_time = now(),
    version = COALESCE(mapping.version, 0) + 1
FROM ranked_mappings AS ranked
WHERE mapping.id = ranked.id
  AND mapping.mapping_type IS DISTINCT FROM CASE
      WHEN ranked.rank_no = 1 THEN 'PREFERRED'
      ELSE 'ALLOWED'
  END;

COMMIT;
