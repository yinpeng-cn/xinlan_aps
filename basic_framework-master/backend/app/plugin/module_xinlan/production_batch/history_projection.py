"""Read-only projection of confirmation history onto current batch/task identities."""

from copy import deepcopy

from sqlalchemy import text

_CURRENT_LINKS_SQL = text("""
WITH active_tasks AS MATERIALIZED (
    SELECT t.id, t.task_no, t.batch_id, t.plan_id, p.generated_at,
           (SELECT g->>'proposal_no' FROM jsonb_array_elements(
               COALESCE(p.summary->'merge_groups','[]'::jsonb)) g
            WHERE g->>'task_no'=t.task_no LIMIT 1) AS merge_id
    FROM public.xinlan_schedule_task t
    JOIN public.xinlan_schedule_plan p ON p.tenant_id=t.tenant_id AND p.id=t.plan_id
    WHERE t.tenant_id=:tenant_id
      AND t.status NOT IN ('CANCELLED','CANCELED')
      AND p.status NOT IN ('CANCELLED','CANCELED')
      AND EXISTS (
          SELECT 1 FROM public.xinlan_schedule_change_audit a
          WHERE a.tenant_id=t.tenant_id AND a.plan_id=p.id
            AND a.change_type='BATCH_SCHEME_CONFIRMED'
            AND COALESCE(a.after_json->>'status','') <> '已撤销')
), members AS MATERIALIZED (
    SELECT id AS task_id, batch_id FROM active_tasks WHERE batch_id IS NOT NULL
    UNION
    SELECT t.id, tb.batch_id FROM active_tasks t
    JOIN public.xinlan_schedule_task_batch tb ON tb.task_id=t.id AND tb.tenant_id=:tenant_id
), current_plan AS (
    SELECT DISTINCT ON (b.id) b.id AS batch_id, t.plan_id
    FROM public.xinlan_production_batch b
    JOIN members m ON m.batch_id=b.id
    JOIN active_tasks t ON t.id=m.task_id
    WHERE b.tenant_id=:tenant_id AND b.production_order_id=ANY(:order_ids)
    ORDER BY b.id, t.generated_at DESC NULLS LAST, t.plan_id DESC
)
SELECT b.id, b.batch_no, b.source_plan_no, b.quantity, cp.plan_id,
       shared.task_no, shared.merge_id, shared.primary_batch_id,
       COALESCE(shared.peers,'[]'::jsonb) AS peers
FROM public.xinlan_production_batch b
LEFT JOIN current_plan cp ON cp.batch_id=b.id
LEFT JOIN LATERAL (
    SELECT t.task_no, t.merge_id, t.batch_id AS primary_batch_id, jsonb_agg(jsonb_build_object(
        'id', peer.id, 'no',peer.batch_no,'source_plan_no',peer.source_plan_no,
        'qty',peer.quantity,'order',po.production_order_no) ORDER BY peer.id) AS peers
    FROM members own
    JOIN active_tasks t ON t.id=own.task_id AND t.plan_id=cp.plan_id
    JOIN members other ON other.task_id=own.task_id AND other.batch_id<>b.id
    JOIN public.xinlan_production_batch peer
      ON peer.tenant_id=:tenant_id AND peer.id=other.batch_id
      AND peer.status NOT IN ('CANCELLED','CANCELED')
    JOIN public.xinlan_production_order po
      ON po.tenant_id=peer.tenant_id AND po.id=peer.production_order_id
    WHERE own.batch_id=b.id
    GROUP BY t.id,t.task_no,t.merge_id,t.batch_id
    ORDER BY count(*) DESC,t.id LIMIT 1
) shared ON true
WHERE b.tenant_id=:tenant_id AND b.production_order_id=ANY(:order_ids)
  AND b.status NOT IN ('CANCELLED','CANCELED')
""")


def project_history(context, current_rows):
    """Keep audit storage intact; only current display references/state are refreshed."""
    context = deepcopy(context)
    by_no = {r["batch_no"]: r for r in current_rows}
    aliases = {r["source_plan_no"]: r["batch_no"] for r in current_rows if r.get("source_plan_no")}
    for row in current_rows:
        for peer in row.get("peers") or []:
            if peer.get("source_plan_no"):
                aliases[peer["source_plan_no"]] = peer["no"]

    def rename(value):
        if isinstance(value, list):
            return [rename(v) for v in value]
        if isinstance(value, dict):
            return {
                k: aliases.get(v, v)
                if k in {"no", "batch_no", "batchNo", "batch"} and isinstance(v, str)
                else rename(v)
                for k, v in value.items()
            }
        return value

    def refresh(item, tail=False):
        row = by_no.get(item.get("no"))
        if not row or not row.get("plan_id"):
            if row and not tail and item.get("chainId"):
                # 方案已被取消或替换：快照里的旧链路号不能再把批次说成已建链，
                # 否则重新生成链路会被"上一轮已排"挡住。任务归属才是当前事实。
                for key in ("chainId", "memberChainId", "sharedChainId"):
                    item[key] = ""
            return item
        peers = row.get("peers") or []
        item["chainId"] = f"DB-LINK-{row['plan_id']}-{row['id']}"
        item["status"] = (
            ("merged" if peers else "independent")
            if tail
            else ("已合缸" if peers else "已生成链路")
        )
        if peers:
            # All members refer to the existing shared task's primary chain.
            # Keep the individual member reference for quantity/task tracing.
            primary = row.get("primary_batch_id") or row["id"]
            item["memberChainId"] = item["chainId"]
            item["chainId"] = f"DB-LINK-{row['plan_id']}-{primary}"
            item["sharedChainId"] = item["chainId"]
            item["mergeId"] = row.get("merge_id") or row.get("task_no") or ""
            item["mergedWith"] = [
                {"order": p["order"], "batch": p["no"], "qty": float(p["qty"])} for p in peers
            ]
            item["mergeTotal"] = float(row["quantity"]) + sum(float(p["qty"]) for p in peers)
        else:
            for key in ("mergedWith", "mergeTotal", "mergeId", "memberChainId", "sharedChainId"):
                item.pop(key, None)
        return item

    histories = rename(context.get("scheme_history") or [])
    # Some older carry audits only copied the merged tail and omitted the other
    # batches of the same confirmed plan. Recover only proven, live members of
    # that plan, never a batch merely because it is READY in the order table.
    represented = {
        item.get("no")
        for snapshot in histories
        if snapshot.get("status") != "已撤销"
        for item in snapshot.get("batches") or []
    }
    own_names = {b.get("batch_no") for b in context.get("batches") or []}
    for row in current_rows:
        if (
            row["batch_no"] not in own_names
            or row["batch_no"] in represented
            or not row.get("plan_id")
        ):
            continue
        owner = next(
            (
                s
                for s in reversed(histories)
                if s.get("status") != "已撤销" and str(s.get("planId")) == str(row["plan_id"])
            ),
            None,
        )
        if owner is not None:
            owner.setdefault("batches", []).append({
                "no": row["batch_no"],
                "qty": float(row["quantity"]),
                "kind": "normal",
            })
            represented.add(row["batch_no"])
    for snapshot in histories:
        if snapshot.get("status") == "已撤销":
            continue
        snapshot["batches"] = [refresh(item) for item in snapshot.get("batches") or []]
        snapshot["tailBatches"] = [
            refresh(item, True) for item in snapshot.get("tailBatches") or []
        ]
        snapshot["lockedQty"] = sum(
            float(item.get("qty") or 0)
            for item in snapshot["batches"]
            if item.get("chainId") and item.get("status") in ("已合缸", "已生成链路")
        )
    context["scheme_history"] = histories
    context["tail_batches"] = [
        refresh(item, True) for item in rename(context.get("tail_batches") or [])
    ]
    return context


async def project_contexts(session, tenant_id, contexts):
    order_ids = sorted({
        int(c["production_order_id"])
        for c in contexts
        if c.get("production_order_id") and c.get("scheme_history")
    })
    if not order_ids:
        return contexts
    result = await session.execute(
        _CURRENT_LINKS_SQL, {"tenant_id": tenant_id, "order_ids": order_ids}
    )
    rows = [dict(r) for r in result.mappings().all()]
    # Names are globally unique within the authenticated tenant. Project all page
    # histories in one bounded query, including peers on another page.
    return [project_history(c, rows) if c.get("scheme_history") else c for c in contexts]
