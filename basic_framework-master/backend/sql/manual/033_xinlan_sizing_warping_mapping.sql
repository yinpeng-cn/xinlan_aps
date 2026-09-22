-- 补齐「浆纱 / 分经」两道工序的产品-工序设备映射。
--
-- 背景：片染链（产品 2886-2890）与束染链（产品 2951-2955）的新路线把工序拆细后，
--       只有 片染/束染/预缩/织造 维护了设备映射，整经、浆纱、分经、穿综、上机
--       五道工序 0 映射，正式排产在 seq 1（整经/球经）就因无设备中断，产出 0 任务。
--
-- 依据（本地 Oracle 抽取切片 ERPUSER 实查，2026-09-22）：
--   1. 浆纱(OP-108)：机台记在 X_CRAFT_SHURANPLAN.JRJITAI，取值只有 J1(17 行)/J2(73 行)；
--      对应设备台账「浆染机台 J1/J2」（车间 WS-DY-04 浆染）。本次 10 张单全部为 J2。
--   2. 分经(OP-107)：X_CRAFT_SHURANPLAN.FJJITAI 记候选组 "F1,F2,F3,F4,F5,F6,F7"，
--      逐缸实排落在 X_CRAFT_SHURANPLANDETAIL.FENJINGJITAI 的单台（全表 F1 出现最多，
--      本次 10 张单全部为 F1）；对应「分经机台 F1..F7」（车间 WS-WP-01 分经）。
--   3. 整经(OP-105)/球经(OP-106)/穿综(OP-109)/上机(OP-110)：ERP 全库没有对应机台列
--      （整经表 X_CRAFT_ZHENGJING 只有 RANSEJITAI 即片染机台；球经只登记球数；
--      穿综表 CHUANZONGPLAN 只有 部门/筘号/穿综数；上机虽登记在织造工艺卡
--      X_ZHIZAOZHIZHOUGONGYIKA.ZHIJIHAO 上，但那是织机号、没有独立的「上机机台」），
--      四道工序一律按「无设备能力工序」处理，由排产服务跳过、不占用设备，
--      本脚本刻意不写映射。
--
-- 影响范围：tenant_id = '1'（默认租户），产品 2886-2890、2951-2955。
-- 写入规模：浆纱 10 行 + 分经 35 行 = 45 行。
-- 幂等：全部 INSERT ... WHERE NOT EXISTS，可重复执行不产生重复行。
-- 回滚：见文件末尾「回滚」段。

BEGIN;

-- 修改前快照，便于审计与回滚核对（只含租户 1）。
CREATE TABLE IF NOT EXISTS public.xinlan_product_resource_mapping_backup_20260922
AS
SELECT *
FROM public.xinlan_product_resource_mapping
WHERE tenant_id = '1';

-- 1. 浆纱：J2 为首选（ERP 实排机台），J1 为候选。
WITH target_operation AS (
    SELECT id AS operation_id
    FROM public.xinlan_operation
    WHERE tenant_id = '1' AND operation_code = 'OP-108'
), target_products AS (
    SELECT unnest(ARRAY[2886, 2887, 2888, 2889, 2890]::bigint[]) AS product_id
), candidates AS (
    SELECT unnest(ARRAY['J2', 'J1']) AS resource_code,
           unnest(ARRAY['PREFERRED', 'ALLOWED']) AS mapping_type
)
INSERT INTO public.xinlan_product_resource_mapping (
    tenant_id, tenant_name, product_id, operation_id, resource_type, resource_code,
    mapping_type, efficiency_factor, effective_from, effective_to, status,
    created_time, updated_time, version
)
SELECT
    '1', '默认租户', product.product_id, operation.operation_id, 'MACHINE',
    candidate.resource_code, candidate.mapping_type, 1.0, now(), NULL, 'ACTIVE',
    now(), now(), 1
FROM target_products AS product
CROSS JOIN target_operation AS operation
CROSS JOIN candidates AS candidate
WHERE NOT EXISTS (
    SELECT 1
    FROM public.xinlan_product_resource_mapping AS existing
    WHERE existing.tenant_id = '1'
      AND existing.product_id = product.product_id
      AND existing.operation_id = operation.operation_id
      AND existing.resource_type = 'MACHINE'
      AND existing.resource_code = candidate.resource_code
);

-- 2. 分经：F1 为首选（ERP 实排机台），F2-F7 为候选。
WITH target_operation AS (
    SELECT id AS operation_id
    FROM public.xinlan_operation
    WHERE tenant_id = '1' AND operation_code = 'OP-107'
), target_products AS (
    SELECT unnest(ARRAY[2951, 2952, 2953, 2954, 2955]::bigint[]) AS product_id
), candidates AS (
    SELECT unnest(ARRAY['F1', 'F2', 'F3', 'F4', 'F5', 'F6', 'F7']) AS resource_code,
           unnest(ARRAY['PREFERRED', 'ALLOWED', 'ALLOWED', 'ALLOWED',
                        'ALLOWED', 'ALLOWED', 'ALLOWED']) AS mapping_type
)
INSERT INTO public.xinlan_product_resource_mapping (
    tenant_id, tenant_name, product_id, operation_id, resource_type, resource_code,
    mapping_type, efficiency_factor, effective_from, effective_to, status,
    created_time, updated_time, version
)
SELECT
    '1', '默认租户', product.product_id, operation.operation_id, 'MACHINE',
    candidate.resource_code, candidate.mapping_type, 1.0, now(), NULL, 'ACTIVE',
    now(), now(), 1
FROM target_products AS product
CROSS JOIN target_operation AS operation
CROSS JOIN candidates AS candidate
WHERE NOT EXISTS (
    SELECT 1
    FROM public.xinlan_product_resource_mapping AS existing
    WHERE existing.tenant_id = '1'
      AND existing.product_id = product.product_id
      AND existing.operation_id = operation.operation_id
      AND existing.resource_type = 'MACHINE'
      AND existing.resource_code = candidate.resource_code
);

-- 执行校验：数量不符直接 RAISE，事务中断、整批不提交（执行方需 ROLLBACK，
-- 或 psql 加 ON_ERROR_STOP=1），避免静默漏写（例如工序编码被改名）。
DO $$
DECLARE
    sizing_cnt bigint;
    warping_cnt bigint;
    skipped_cnt bigint;
    backup_cnt bigint;
    mapping_cnt bigint;
BEGIN
    SELECT count(*) INTO sizing_cnt
    FROM public.xinlan_product_resource_mapping AS m
    WHERE m.tenant_id = '1' AND m.status = 'ACTIVE'
      AND m.product_id IN (2886, 2887, 2888, 2889, 2890)
      AND m.operation_id = (SELECT id FROM public.xinlan_operation
                            WHERE tenant_id = '1' AND operation_code = 'OP-108');

    SELECT count(*) INTO warping_cnt
    FROM public.xinlan_product_resource_mapping AS m
    WHERE m.tenant_id = '1' AND m.status = 'ACTIVE'
      AND m.product_id IN (2951, 2952, 2953, 2954, 2955)
      AND m.operation_id = (SELECT id FROM public.xinlan_operation
                            WHERE tenant_id = '1' AND operation_code = 'OP-107');

    -- 整经/球经/穿综/上机 必须保持 0 映射：它们靠排产服务按无设备工序跳过。
    SELECT count(*) INTO skipped_cnt
    FROM public.xinlan_product_resource_mapping AS m
    WHERE m.tenant_id = '1' AND m.status = 'ACTIVE'
      AND m.product_id IN (2886, 2887, 2888, 2889, 2890, 2951, 2952, 2953, 2954, 2955)
      AND m.operation_id IN (SELECT id FROM public.xinlan_operation
                             WHERE tenant_id = '1'
                               AND operation_code IN ('OP-105', 'OP-106', 'OP-109', 'OP-110'));

    -- 备份必须真的落盘：备份行数应为「当前租户 1 行数 - 本次新增的 45 行」。
    SELECT count(*) INTO backup_cnt
    FROM public.xinlan_product_resource_mapping_backup_20260922;

    SELECT count(*) INTO mapping_cnt
    FROM public.xinlan_product_resource_mapping
    WHERE tenant_id = '1';

    IF backup_cnt = 0 THEN
        RAISE EXCEPTION '备份表为空，拒绝提交';
    END IF;
    IF backup_cnt <> mapping_cnt - 45 THEN
        RAISE EXCEPTION '备份表 % 行 与 当前租户1 % 行 不匹配（应为 当前-45）',
            backup_cnt, mapping_cnt;
    END IF;

    IF sizing_cnt <> 10 THEN
        RAISE EXCEPTION '浆纱(OP-108)映射应为 10 行，实际 %', sizing_cnt;
    END IF;
    IF warping_cnt <> 35 THEN
        RAISE EXCEPTION '分经(OP-107)映射应为 35 行，实际 %', warping_cnt;
    END IF;
    IF skipped_cnt <> 0 THEN
        RAISE EXCEPTION '整经/球经/穿综/上机 应为 0 映射，实际 %', skipped_cnt;
    END IF;
END $$;

COMMIT;

-- ============================================================
-- 复核（执行后人工核对）
-- ============================================================
-- A. 覆盖度：10 个产品 × 7 道工序，整经/球经/穿综/上机 期望 0，其余 > 0
SELECT
    route.product_id,
    step.seq_no,
    step.operation_id,
    operation.operation_name,
    count(mapping.id) AS mapped_cnt,
    string_agg(DISTINCT mapping.resource_code || ':' || mapping.mapping_type,
               ',' ORDER BY mapping.resource_code || ':' || mapping.mapping_type) AS detail
FROM public.xinlan_process_route AS route
JOIN public.xinlan_process_operation AS step
  ON step.route_id = route.id AND step.status = 'ACTIVE'
LEFT JOIN public.xinlan_operation AS operation ON operation.id = step.operation_id
LEFT JOIN public.xinlan_product_resource_mapping AS mapping
  ON mapping.product_id = route.product_id
 AND mapping.operation_id = step.operation_id
 AND mapping.resource_type = 'MACHINE'
 AND mapping.status = 'ACTIVE'
WHERE route.tenant_id = '1'
  AND route.status = 'ACTIVE'
  AND route.product_id IN (2886, 2887, 2888, 2889, 2890, 2951, 2952, 2953, 2954, 2955)
GROUP BY route.product_id, step.seq_no, step.operation_id, operation.operation_name
ORDER BY route.product_id, step.seq_no;

-- B. 新增行数（期望 浆纱 10 / 分经 35）
SELECT operation.operation_name, mapping.resource_code, count(*) AS rows_cnt
FROM public.xinlan_product_resource_mapping AS mapping
JOIN public.xinlan_operation AS operation ON operation.id = mapping.operation_id
WHERE mapping.tenant_id = '1'
  AND mapping.product_id IN (2886, 2887, 2888, 2889, 2890, 2951, 2952, 2953, 2954, 2955)
  AND operation.operation_code IN ('OP-108', 'OP-107')
GROUP BY operation.operation_name, mapping.resource_code
ORDER BY operation.operation_name, mapping.resource_code;

-- C. 每 (产品, 工序) 的首选唯一性（期望 diff_cnt = 0）
WITH preferred AS (
    SELECT product_id, operation_id, count(*) AS cnt
    FROM public.xinlan_product_resource_mapping
    WHERE tenant_id = '1' AND status = 'ACTIVE' AND mapping_type = 'PREFERRED'
      AND product_id IN (2886, 2887, 2888, 2889, 2890, 2951, 2952, 2953, 2954, 2955)
    GROUP BY product_id, operation_id
)
SELECT count(*) AS diff_cnt FROM preferred WHERE cnt > 1;

-- ============================================================
-- 回滚
-- ============================================================
-- 1) 精确回滚（只删本次新增的两类映射）：
-- DELETE FROM public.xinlan_product_resource_mapping
-- WHERE tenant_id = '1'
--   AND product_id IN (2886, 2887, 2888, 2889, 2890, 2951, 2952, 2953, 2954, 2955)
--   AND operation_id IN (
--       (SELECT id FROM public.xinlan_operation WHERE tenant_id='1' AND operation_code='OP-108'),
--       (SELECT id FROM public.xinlan_operation WHERE tenant_id='1' AND operation_code='OP-107')
--   );
-- 2) 整表回滚（把本轮之前的快照还原，需先清空再插入）：
--    TRUNCATE public.xinlan_product_resource_mapping;
--    INSERT INTO public.xinlan_product_resource_mapping
--    SELECT * FROM public.xinlan_product_resource_mapping_backup_20260922;
