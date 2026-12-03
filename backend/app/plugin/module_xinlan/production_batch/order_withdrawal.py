"""Withdraw an order and the other members of the shared tasks it uses."""

from datetime import datetime, timezone
import json
from uuid import uuid4

from sqlalchemy import text

from app.core.exceptions import CustomException

from .production_stage import load_mes_order_facts


_ORDER_TASKS = text("""
    WITH RECURSIVE members AS MATERIALIZED (
        SELECT t.id AS task_id, t.batch_id
        FROM public.xinlan_schedule_task t
        JOIN public.xinlan_schedule_plan p ON p.tenant_id=t.tenant_id AND p.id=t.plan_id
        WHERE t.tenant_id=:tenant_id AND t.batch_id IS NOT NULL
          AND t.status NOT IN ('CANCELLED','CANCELED') AND p.status NOT IN ('CANCELLED','CANCELED')
        UNION
        SELECT t.id, tb.batch_id
        FROM public.xinlan_schedule_task_batch tb
        JOIN public.xinlan_schedule_task t ON t.tenant_id=tb.tenant_id AND t.id=tb.task_id
        JOIN public.xinlan_schedule_plan p ON p.tenant_id=t.tenant_id AND p.id=t.plan_id
        LEFT JOIN public.xinlan_machine m ON m.tenant_id=t.tenant_id AND m.id=t.machine_id
        WHERE tb.tenant_id=:tenant_id
          AND t.status NOT IN ('CANCELLED','CANCELED') AND p.status NOT IN ('CANCELLED','CANCELED')
          AND (t.batch_id IS NULL OR upper(m.machine_type) LIKE '%DYE%' OR m.machine_type LIKE '%染%'
               OR EXISTS (
                   SELECT 1 FROM jsonb_array_elements(NULLIF(p.summary->'merge_groups','null'::jsonb)) g
                   WHERE g->>'task_no'=t.task_no
               ))
    ), affected(batch_id) AS (
        SELECT id FROM public.xinlan_production_batch
        WHERE tenant_id=:tenant_id AND production_order_id=:order_id
          AND status NOT IN ('CANCELLED','CANCELED')
        UNION
        SELECT other.batch_id FROM affected a
        JOIN members own ON own.batch_id=a.batch_id
        JOIN members other ON other.task_id=own.task_id
    ), scoped AS (
        SELECT DISTINCT m.task_id FROM members m JOIN affected a USING (batch_id)
    )
    SELECT t.id, t.plan_id, t.task_no, t.status,
           ARRAY(SELECT m.batch_id FROM members m WHERE m.task_id=t.id) AS batch_ids
    FROM public.xinlan_schedule_task t JOIN scoped s ON s.task_id=t.id
    WHERE t.tenant_id=:tenant_id ORDER BY t.id FOR UPDATE OF t
""")

_DISPATCH_STATUSES = ("SENDING", "SENT", "WAITING_RECEIPT", "PARTIAL", "RECEIVED", "RUNNING", "COMPLETED")
_EXECUTED_STATUSES = {"RUNNING", "IN_PROGRESS", "STARTED", "COMPLETED", "CLOSED", "DONE", "FINISHED"}


def _withdrawn_snapshot(snapshot, batches, whole_order, now, reason, user_id):
    """Append a snapshot revision for the order, retaining unrelated peer batches."""
    ids = {str(row["id"]) for row in batches}
    names = {row["batch_no"] for row in batches}
    aliases = {row["source_plan_no"] for row in batches if row["source_plan_no"]}

    def withdrawn(item):
        return (whole_order or str(item.get("id")) in ids or item.get("no") in names
                or (item.get("id") is None and item.get("no") in aliases))

    original = snapshot.get("batches") or []
    original_tails = snapshot.get("tailBatches") or []
    remaining = [item for item in original if not withdrawn(item)]
    tails = [item for item in original_tails if not withdrawn(item)]
    if not whole_order and len(remaining) == len(original) and len(tails) == len(original_tails):
        return None
    removed_qty = sum(float(item.get("qty") or 0) for item in original
                      if withdrawn(item) and item.get("status") != "进入未排数")
    rolled_back = not remaining and not tails
    return {
        **snapshot,
        "batches": original if rolled_back else remaining,
        "tailBatches": original_tails if rolled_back else tails,
        "status": "已撤销" if rolled_back else "有效",
        "lockedQty": sum(float(item.get("qty") or 0) for item in remaining
                         if item.get("chainId") and item.get("status") in {"已合缸", "已生成链路"}),
        "unplannedAfter": float(snapshot.get("unplannedAfter") or 0) + removed_qty,
        "withdrawnAt": now.isoformat(),
        "withdrawnBy": str(user_id or "system"),
        "events": [*(snapshot.get("events") or []), {"at": now.isoformat(), "text": reason}],
    }


async def _check_issued(session, params, batches, tasks):
    facts = await load_mes_order_facts(session, params["tenant_id"], [params["order_id"]])
    if any(row["mes_withdraw_blocked"] for row in facts.values()):
        raise CustomException(msg="订单已下发或正在下发 MES，不能撤回", status_code=409)

    if (any(row["status"] in _EXECUTED_STATUSES for row in tasks)
            or any(row["actual_started_at"] or row["actual_finished_at"]
                   or row["status"] in _EXECUTED_STATUSES for row in batches)
            or await session.scalar(text("""
                SELECT EXISTS (SELECT 1 FROM public.xinlan_production_report
                WHERE tenant_id=:tenant_id AND is_valid
                  AND (batch_id=ANY(:batch_ids) OR task_id=ANY(:task_ids)))
            """), params)):
        raise CustomException(msg="本单或共享任务已有生产实绩，不能撤回", status_code=409)

    has_dispatch, has_erp = (await session.execute(text("""
        SELECT to_regclass('public.xinlan_mes_csv_dispatch') IS NOT NULL,
               to_regclass('public.xinlan_mes_erp_sequence') IS NOT NULL
    """))).one()
    mes_params = {**params, "batch_nos": [row["batch_no"] for row in batches],
                  "dispatch_statuses": list(_DISPATCH_STATUSES)}
    if has_dispatch and await session.scalar(text("""
        SELECT EXISTS (
            SELECT 1 FROM public.xinlan_mes_csv_dispatch d
            WHERE d.tenant_id=:tenant_id AND d.status=ANY(:dispatch_statuses)
              AND (d.batch_no=ANY(:batch_nos) OR EXISTS (
                SELECT 1 FROM jsonb_array_elements(d.payload) item
                CROSS JOIN LATERAL jsonb_array_elements_text(item->'task_ids') ids(task_id)
                WHERE ids.task_id::bigint=ANY(:task_ids)
              ))
        )
    """), mes_params):
        raise CustomException(msg="本单或共享任务已下发或正在下发 MES，不能撤回", status_code=409)
    if has_erp and await session.scalar(text("""
        SELECT EXISTS (SELECT 1 FROM public.xinlan_mes_erp_sequence
        WHERE tenant_id=:tenant_id AND batch_no=ANY(:batch_nos))
    """), mes_params):
        raise CustomException(msg="本单或共享任务已下发 MES，不能撤回", status_code=409)


async def withdraw_order(session, tenant_id, order_no, reason, user_id, release_resources):
    """Cancel live chains and reopen the affected quantities in one transaction."""
    for key in (f"xinlan:production-batch-chain:{tenant_id}:{order_no}", f"formal-schedule:{tenant_id}"):
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": key})

    params = {"tenant_id": tenant_id, "order_no": order_no}
    order_id = await session.scalar(text("""
        SELECT id FROM public.xinlan_production_order
        WHERE tenant_id=:tenant_id AND production_order_no=:order_no
    """), params)
    if order_id is None:
        raise CustomException(msg="生产订单不存在", status_code=404)
    params["order_id"] = order_id

    tasks = (await session.execute(_ORDER_TASKS, params)).mappings().all()
    linked_ids = {batch_id for task in tasks for batch_id in task["batch_ids"]}
    batches = (await session.execute(text("""
        SELECT b.id, b.tenant_name, b.batch_no, b.source_plan_no, b.status,
               b.actual_started_at, b.actual_finished_at, o.production_order_no
        FROM public.xinlan_production_batch b
        JOIN public.xinlan_production_order o ON o.tenant_id=b.tenant_id AND o.id=b.production_order_id
        WHERE b.tenant_id=:tenant_id AND (b.id=ANY(:linked_ids)
              OR (b.production_order_id=:order_id AND b.status NOT IN ('CANCELLED','CANCELED')))
        ORDER BY b.id FOR UPDATE OF b
    """), {**params, "linked_ids": sorted(linked_ids)})).mappings().all()
    params.update(task_ids=[task["id"] for task in tasks], batch_ids=[row["id"] for row in batches])
    await _check_issued(session, params, batches, tasks)

    now = datetime.now(timezone.utc)
    params.update(now=now, user_id=user_id, reason=reason, plan_ids=sorted({task["plan_id"] for task in tasks}),
                  task_nos=[task["task_no"] for task in tasks])
    order_batches = {order_no: []}
    for row in batches:
        order_batches.setdefault(row["production_order_no"], []).append(row)
    audits = (await session.execute(text("""
        SELECT DISTINCT ON (after_json->>'productionOrderNo', after_json->>'round')
               plan_id, tenant_name, change_type, after_json, operated_at
        FROM public.xinlan_schedule_change_audit
        WHERE tenant_id=:tenant_id AND after_json->>'productionOrderNo'=ANY(:order_nos)
          AND change_type IN ('BATCH_SCHEME_CONFIRMED','BATCH_SCHEME_ROLLED_BACK')
        ORDER BY after_json->>'productionOrderNo', after_json->>'round', id DESC
    """), {**params, "order_nos": list(order_batches)})).mappings().all()

    batch_plans = {}
    for task in tasks:
        batch_plans.update(dict.fromkeys(task["batch_ids"], task["plan_id"]))
    for audit in audits:
        if audit["change_type"] != "BATCH_SCHEME_CONFIRMED":
            continue
        snapshot = audit["after_json"]
        owner = snapshot["productionOrderNo"]
        revised = _withdrawn_snapshot(snapshot, order_batches[owner], owner == order_no, now, reason, user_id)
        if revised is None:
            continue
        await session.execute(text("""
            INSERT INTO public.xinlan_schedule_change_audit (
                tenant_id,tenant_name,plan_id,change_type,before_json,after_json,
                reason_text,operated_by,operated_at,created_time
            ) VALUES (
                :tenant_id,:tenant_name,:plan_id,:change_type,CAST(:before AS jsonb),CAST(:after AS jsonb),
                :reason,:user_id,:operated_at,:now
            )
        """), {**params, "plan_id": audit["plan_id"], "tenant_name": audit["tenant_name"],
               "change_type": "BATCH_SCHEME_ROLLED_BACK" if revised["status"] == "已撤销" else "BATCH_SCHEME_CONFIRMED",
               "operated_at": now if revised["status"] == "已撤销" else audit["operated_at"],
               "before": json.dumps(snapshot, ensure_ascii=False), "after": json.dumps(revised, ensure_ascii=False)})
        if owner == order_no:
            for batch in order_batches[owner]:
                batch_plans.setdefault(batch["id"], audit["plan_id"])

    reopened_ids = set(batch_plans) | {
        row["id"] for row in order_batches[order_no] if row["status"] == "SCHEDULED"
    }
    if not reopened_ids:
        return

    await session.execute(text("""
        UPDATE public.xinlan_schedule_task
        SET status='CANCELLED', lock_state='UNLOCKED', updated_time=:now, updated_id=:user_id,
            version=COALESCE(version,0)+1
        WHERE tenant_id=:tenant_id AND id=ANY(:task_ids)
    """), params)
    await release_resources(session, tenant_id, params["task_ids"], now)

    # Retire the accepted proposal for the removed shared task so a future
    # confirmation resolves the two tails from the new, explicitly chosen proposal.
    await session.execute(text("""
        UPDATE public.xinlan_merge_proposal mp
        SET status='REJECTED', confirmed_reason=:reason
        WHERE mp.tenant_id=:tenant_id AND mp.status IN ('ACCEPTED','CONFIRMED','PRECONFIRMED')
          AND EXISTS (
            SELECT 1 FROM public.xinlan_schedule_plan p
            CROSS JOIN LATERAL jsonb_array_elements(NULLIF(p.summary->'merge_groups','null'::jsonb)) g
            WHERE p.tenant_id=mp.tenant_id AND p.id=ANY(:plan_ids)
              AND g->>'task_no'=ANY(:task_nos) AND g->>'proposal_no'=mp.proposal_no
          )
    """), params)
    await session.execute(text("""
        UPDATE public.xinlan_schedule_plan p
        SET status=CASE WHEN EXISTS (
                SELECT 1 FROM public.xinlan_schedule_task t
                WHERE t.tenant_id=p.tenant_id AND t.plan_id=p.id AND t.status NOT IN ('CANCELLED','CANCELED')
            ) THEN p.status ELSE 'CANCELLED' END,
            summary=CASE WHEN jsonb_typeof(p.summary->'merge_groups')='array' THEN
                jsonb_set(p.summary, '{merge_groups}', COALESCE((
                    SELECT jsonb_agg(g ORDER BY ord) FROM jsonb_array_elements(NULLIF(p.summary->'merge_groups','null'::jsonb))
                        WITH ORDINALITY groups(g, ord)
                    WHERE NOT COALESCE(g->>'task_no'=ANY(:task_nos),false)
                ), '[]'::jsonb)) ELSE p.summary END,
            updated_time=:now, updated_id=:user_id
        WHERE p.tenant_id=:tenant_id AND p.id=ANY(:plan_ids)
    """), params)
    await session.execute(text("""
        UPDATE public.xinlan_production_batch b
        SET status=CASE WHEN EXISTS (
                SELECT 1 FROM public.xinlan_purchase_requirement r
                WHERE r.tenant_id=b.tenant_id AND r.batch_id=b.id AND r.shortage_qty>r.received_qty
            ) THEN 'MATERIAL_WAIT' ELSE 'READY' END,
            updated_time=:now, updated_id=:user_id, version=COALESCE(b.version,0)+1
        WHERE b.tenant_id=:tenant_id AND b.id=ANY(:reopened_ids) AND b.status NOT IN ('CANCELLED','CANCELED')
    """), {**params, "reopened_ids": sorted(reopened_ids)})
    await session.execute(text("""
        UPDATE public.xinlan_production_order
        SET status='DRAFT', confirmed_by=NULL, confirmed_at=NULL,
            updated_time=:now, updated_id=:user_id, version=COALESCE(version,0)+1
        WHERE tenant_id=:tenant_id AND id=:order_id AND status='CONFIRMED'
    """), params)

    event_rows = [{**params, "plan_id": batch_plans[row["id"]], "batch_id": row["id"],
                   "tenant_name": row["tenant_name"], "event_no": f"WITHDRAW-{uuid4().hex}"}
                  for row in batches if row["id"] in batch_plans]
    if event_rows:
        await session.execute(text("""
            INSERT INTO public.xinlan_schedule_lock_event (
                tenant_id,tenant_name,event_no,batch_id,plan_id,action,reason_code,
                reason_text,operated_by,operated_at
            ) VALUES (
                :tenant_id,:tenant_name,:event_no,:batch_id,:plan_id,'WITHDRAW','CHAIN_WITHDRAWN',
                :reason,:user_id,:now
            )
        """), event_rows)
