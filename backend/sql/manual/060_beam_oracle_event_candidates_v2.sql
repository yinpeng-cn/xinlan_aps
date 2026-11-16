-- 织轴生命周期候选事件 v2（扩展 053：出库/上机/入库三类新候选，OFF_MACHINE 分支与 053 完全一致以保证幂等）。
-- 口径（2026-11-11 拍板）：台账「已出库」＝染色开工实际凭据；工艺卡「已上机/已了机」＝上机/了机凭据；
-- 台账「已入库」只是实际释放凭据，置空轴必须等 入库时刻＋周转缓冲（系统设置 beam_turnaround_hours）走完，
-- 缓冲判定放在后端驱动（视图不读配置）。
CREATE OR REPLACE VIEW stg.v_beam_oracle_event_candidates AS
SELECT b.tenant_id,b.id AS beam_id,b.beam_code,b.occupancy_cycle_id AS cycle_id,
       'ORACLE_X_ZHIZAOZHIZHOUGONGYIKA'::text AS source_system,
       'OFF_MACHINE:'||trim(k.id)||':'||k.liaojishijian::text AS source_event_id,
       'OFF_MACHINE'::text AS event_type,
       k.liaojishijian AT TIME ZONE 'Asia/Shanghai' AS occurred_at,
       k.status AS source_status,
       CASE WHEN coalesce(trim(k.status),'')<>'已了机' THEN 'SOURCE_NOT_ACTUALLY_OFF'
            WHEN b.occupancy_cycle_id IS NULL THEN 'MISSING_ACTUAL_APS_CYCLE'
            WHEN b.status<>'OCCUPIED' THEN 'APS_TRANSITION_NOT_READY'
            WHEN b.current_batch_id IS NULL OR po.id IS NULL OR p.id IS NULL
              OR nullif(trim(po.production_order_no),'') IS NULL OR nullif(trim(p.product_code),'') IS NULL
              THEN 'MISSING_CYCLE_ORDER_PRODUCT'
            WHEN nullif(trim(k.po),'') IS NULL OR
              regexp_replace(upper(trim(k.po)), '-0*([0-9]+)$', '-\1')
                <> regexp_replace(upper(trim(po.production_order_no)), '-0*([0-9]+)$', '-\1')
              THEN 'SOURCE_ORDER_CYCLE_MISMATCH'
            WHEN coalesce(upper(trim(k.item)),'')<>upper(trim(p.product_code))
              THEN 'SOURCE_PRODUCT_CYCLE_MISMATCH'
            WHEN k.shangzhoushijian IS NULL OR k.liaojishijian<k.shangzhoushijian THEN 'INVALID_SOURCE_ORDER'
            WHEN b.cycle_started_at IS NULL
              OR k.shangzhoushijian AT TIME ZONE 'Asia/Shanghai'<b.cycle_started_at
              OR k.liaojishijian AT TIME ZONE 'Asia/Shanghai'<b.cycle_started_at THEN 'STALE_PREVIOUS_CYCLE'
            WHEN k.liaojishijian AT TIME ZONE 'Asia/Shanghai'>now() THEN 'FUTURE_NOT_ACTUAL'
            ELSE NULL END AS blocking_reason,
       k.po AS source_order_no,k.item AS source_product_code,
       po.production_order_no AS current_order_no,p.product_code AS current_product_code,
       b.current_batch_id AS batch_id, NULL::bigint AS machine_id
FROM stg.stg_raw_x_zhizaozhizhougongyika k
JOIN public.xinlan_beam b ON b.tenant_id='1' AND b.beam_code=upper(trim(k.zhizhoutiaomao))
LEFT JOIN public.xinlan_production_batch pb ON pb.id=b.current_batch_id AND pb.tenant_id=b.tenant_id
LEFT JOIN public.xinlan_production_order po ON po.id=pb.production_order_id AND po.tenant_id=b.tenant_id
LEFT JOIN public.xinlan_sales_order_line sol ON sol.id=po.sales_order_line_id AND sol.tenant_id=b.tenant_id
LEFT JOIN public.xinlan_product p ON p.id=sol.product_id AND p.tenant_id=b.tenant_id
WHERE k.liaojishijian IS NOT NULL

UNION ALL
-- 出库 → DYE_STARTED：空轴离库赴染色（新占用周期，cycle_id 按 条码+出库时刻 生成，天然幂等）
SELECT b.tenant_id,b.id,b.beam_code,
       'ORACLE-OUT:'||upper(trim(g.zhizhoutiaoma))||':'||to_char(g.chukushijian,'YYYYMMDDHH24MISS')::varchar,
       'ORACLE_X_ZHIZAOZHIZHOUGUANLI'::text,
       'DYE_STARTED:'||upper(trim(g.zhizhoutiaoma))||':'||to_char(g.chukushijian,'YYYYMMDDHH24MI')::text,
       'DYE_STARTED'::text,
       g.chukushijian AT TIME ZONE 'Asia/Shanghai',
       g.status,
       CASE WHEN coalesce(trim(g.status),'')<>'已出库' THEN 'SOURCE_NOT_OUTBOUND'
            WHEN g.chukushijian IS NULL THEN 'MISSING_OUTBOUND_TIME'
            WHEN b.status<>'AVAILABLE' THEN 'APS_TRANSITION_NOT_READY'
            WHEN g.chukushijian AT TIME ZONE 'Asia/Shanghai'>now() THEN 'FUTURE_NOT_ACTUAL'
            WHEN nullif(trim(g.po),'') IS NULL THEN 'MISSING_SOURCE_ORDER'
            WHEN o.id IS NULL THEN 'MISSING_ORDER_FOR_PO'
            ELSE NULL END,
       g.po, g.item, o.production_order_no, p.product_code,
       CASE WHEN (SELECT count(*) FROM public.xinlan_production_batch x
                  WHERE x.tenant_id='1' AND x.production_order_id=o.id
                    AND upper(coalesce(x.status,'')) NOT IN ('CANCELLED','COMPLETED')) = 1
            THEN (SELECT min(x.id) FROM public.xinlan_production_batch x
                  WHERE x.tenant_id='1' AND x.production_order_id=o.id
                    AND upper(coalesce(x.status,'')) NOT IN ('CANCELLED','COMPLETED'))
            ELSE NULL END::bigint,
       NULL::bigint
FROM stg.stg_raw_x_zhizaozhizhouguanli g
JOIN public.xinlan_beam b ON b.tenant_id='1' AND b.beam_code=upper(trim(g.zhizhoutiaoma))
LEFT JOIN public.xinlan_production_order o
       ON o.tenant_id='1' AND o.production_order_no = regexp_replace(upper(trim(g.po)),'-0*([0-9]+)$','-\1')
LEFT JOIN public.xinlan_sales_order_line sol ON sol.id=o.sales_order_line_id AND sol.tenant_id='1'
LEFT JOIN public.xinlan_product p ON p.id=sol.product_id AND p.tenant_id='1'
WHERE g.chukushijian IS NOT NULL
GROUP BY b.tenant_id,b.id,b.beam_code,g.zhizhoutiaoma,g.chukushijian,g.status,g.po,g.item,
         o.id,o.production_order_no,p.product_code

UNION ALL
-- 上机 → MOUNT_STARTED：工艺卡已上机（满轴→上织机中），周期沿用 APS 当前占用周期
SELECT b.tenant_id,b.id,b.beam_code,b.occupancy_cycle_id,
       'ORACLE_X_ZHIZAOZHIZHOUGONGYIKA'::text,
       'MOUNT_STARTED:'||trim(k.id)||':'||k.shangzhoushijian::text,
       'MOUNT_STARTED'::text,
       k.shangzhoushijian AT TIME ZONE 'Asia/Shanghai',
       k.status,
       CASE WHEN coalesce(trim(k.status),'')<>'已上机' THEN 'SOURCE_NOT_MOUNTED'
            WHEN b.occupancy_cycle_id IS NULL THEN 'MISSING_ACTUAL_APS_CYCLE'
            WHEN b.status<>'FULL' THEN 'APS_TRANSITION_NOT_READY'
            WHEN b.cycle_started_at IS NULL
              OR k.shangzhoushijian AT TIME ZONE 'Asia/Shanghai'<b.cycle_started_at THEN 'STALE_PREVIOUS_CYCLE'
            WHEN k.shangzhoushijian AT TIME ZONE 'Asia/Shanghai'>now() THEN 'FUTURE_NOT_ACTUAL'
            ELSE NULL END,
       k.po, k.item, NULL::varchar, NULL::varchar,
       b.current_batch_id, NULL::bigint
FROM stg.stg_raw_x_zhizaozhizhougongyika k
JOIN public.xinlan_beam b ON b.tenant_id='1' AND b.beam_code=upper(trim(k.zhizhoutiaomao))
WHERE k.shangzhoushijian IS NOT NULL

UNION ALL
-- 入库 → TURNOVER_COMPLETED 候选：了机待周转＋入库实际凭据；置空轴还须等周转缓冲（后端驱动判定）
SELECT b.tenant_id,b.id,b.beam_code,b.occupancy_cycle_id,
       'ORACLE_X_ZHIZAOZHIZHOUGUANLI'::text,
       'TURNOVER:'||upper(trim(g.zhizhoutiaoma))||':'||to_char(g.rukushijian,'YYYYMMDDHH24MI')::text,
       'TURNOVER_COMPLETED'::text,
       g.rukushijian AT TIME ZONE 'Asia/Shanghai',
       g.status,
       CASE WHEN coalesce(trim(g.status),'')<>'已入库' THEN 'SOURCE_NOT_INBOUND'
            WHEN g.rukushijian IS NULL THEN 'MISSING_INBOUND_TIME'
            WHEN b.status<>'TURNAROUND' THEN 'APS_TRANSITION_NOT_READY'
            WHEN b.actual_event_cycle_id IS DISTINCT FROM b.occupancy_cycle_id THEN 'MISSING_ACTUAL_OFF'
            WHEN g.rukushijian AT TIME ZONE 'Asia/Shanghai'>now() THEN 'FUTURE_NOT_ACTUAL'
            ELSE NULL END,
       g.po, g.item, NULL::varchar, NULL::varchar,
       b.current_batch_id, NULL::bigint
FROM stg.stg_raw_x_zhizaozhizhouguanli g
JOIN public.xinlan_beam b ON b.tenant_id='1' AND b.beam_code=upper(trim(g.zhizhoutiaoma))
WHERE g.rukushijian IS NOT NULL;
