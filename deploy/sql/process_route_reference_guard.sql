-- APS_PROCESS_ROUTE_GUARD_V1_BEGIN
-- 内联于 flows_latest_fixed.json 的 21 段前。此文件是片段，不单独执行。
-- 只新增约束，不追溯校验旧悬空引用；既有坏数据仍须独立审计修复。
-- 首次安装短锁等待；拿不到锁报错退出，下次空闲时重试，不长时间堵住排产。
BEGIN;
DO $$
DECLARE old_timeout text := current_setting('lock_timeout');
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid='public.xinlan_schedule_task'::regclass
          AND conname='fk_aps_task_process_step'
          AND contype='f'
          AND confrelid='public.xinlan_process_operation'::regclass
    ) THEN
        PERFORM set_config('lock_timeout','1s',true);
        ALTER TABLE public.xinlan_schedule_task
          ADD CONSTRAINT fk_aps_task_process_step
          FOREIGN KEY (process_operation_id)
          REFERENCES public.xinlan_process_operation(id)
          ON DELETE RESTRICT NOT VALID;
        PERFORM set_config('lock_timeout',old_timeout,true);
    END IF;
END $$;
-- 立即释放首次 DDL 锁；下面的装载与清理在同一个新事务中完成。
COMMIT;
BEGIN;

DO $$
BEGIN
    IF NOT pg_try_advisory_xact_lock(hashtext('xinlan_public_upsert_load')::bigint) THEN
        RAISE EXCEPTION '另一个 public 回写正在运行，本轮停止，未执行工艺回写/清理';
    END IF;
END $$;

CREATE TEMP TABLE _aps_loaded_process_tables(table_name text PRIMARY KEY) ON COMMIT DROP;

-- 有任务的路线一旦改变工序集合/顺序/状态，冻结该版本整条路线。
-- 不按 sequence_no 自动改指任务，不将历史步骤混入当前有效工序。
CREATE TEMP TABLE _aps_frozen_routes ON COMMIT DROP AS
WITH route_pairs AS (
    SELECT pr.tenant_id,pr.id AS route_id,cr.id AS clean_route_id,
           pr.route_code,pr.route_version
    FROM public.xinlan_process_route pr
    JOIN stg.stg_clean_process_route cr
      ON cr.tenant_id=pr.tenant_id AND cr.route_code=pr.route_code
     AND cr.route_version=pr.route_version
    WHERE EXISTS (
        SELECT 1 FROM public.xinlan_process_operation po
        JOIN public.xinlan_schedule_task t ON t.process_operation_id=po.id
        WHERE po.tenant_id=pr.tenant_id AND po.route_id=pr.id
    )
), changed AS (
    SELECT r.* FROM route_pairs r
    WHERE EXISTS (
        (SELECT po.seq_no,o.operation_code,po.status
         FROM public.xinlan_process_operation po
         JOIN public.xinlan_operation o ON o.id=po.operation_id AND o.tenant_id=po.tenant_id
         WHERE po.tenant_id=r.tenant_id AND po.route_id=r.route_id
         EXCEPT
         SELECT co.seq_no,ck.operation_code,co.status
         FROM stg.stg_clean_process_operation co
         JOIN stg.stg_clean_operation ck ON ck.id=co.operation_id AND ck.tenant_id=co.tenant_id
         WHERE co.tenant_id=r.tenant_id AND co.route_id=r.clean_route_id)
        UNION ALL
        (SELECT co.seq_no,ck.operation_code,co.status
         FROM stg.stg_clean_process_operation co
         JOIN stg.stg_clean_operation ck ON ck.id=co.operation_id AND ck.tenant_id=co.tenant_id
         WHERE co.tenant_id=r.tenant_id AND co.route_id=r.clean_route_id
         EXCEPT
         SELECT po.seq_no,o.operation_code,po.status
         FROM public.xinlan_process_operation po
         JOIN public.xinlan_operation o ON o.id=po.operation_id AND o.tenant_id=po.tenant_id
         WHERE po.tenant_id=r.tenant_id AND po.route_id=r.route_id)
    )
)
SELECT * FROM changed;
CREATE UNIQUE INDEX ON _aps_frozen_routes(tenant_id,route_id);

DO $$
DECLARE n bigint; sample jsonb;
BEGIN
    SELECT count(*) INTO n FROM _aps_frozen_routes;
    IF n=0 THEN RETURN; END IF;
    SELECT jsonb_agg(to_jsonb(r)) INTO sample
      FROM (SELECT * FROM _aps_frozen_routes ORDER BY tenant_id,route_id LIMIT 20) r;
    INSERT INTO stg.etl_log
      (etl_batch_id,table_name,stage,src_factory,attempt_no,processed_rows,rejected_rows,
       error_detail,started_at,finished_at,status)
    SELECT floor(extract(epoch FROM clock_timestamp()))::int,
      '(21_route_reference_guard)','load_public',NULL,
      coalesce((SELECT max(attempt_no)+1 FROM stg.etl_log
                WHERE table_name='(21_route_reference_guard)'),1),0,n,
      jsonb_build_object('error_type','REFERENCED_ROUTE_CHANGE',
        'message','在用路线版本的工序结构改变，保留原路线、步骤和排产参数；其他数据继续同步',
        'hint','核对 Oracle 工艺来源；确需变更请发布新路线版本并重新生成受影响的未执行方案，禁止按序号改指已执行任务',
        'sample_routes',sample),clock_timestamp(),clock_timestamp(),'PARTIAL';
    RAISE WARNING '[工艺引用保护] % 条在用路线保持原版本，详见 etl_log REFERENCED_ROUTE_CHANGE',n;
END $$;
-- APS_PROCESS_ROUTE_GUARD_V1_END
