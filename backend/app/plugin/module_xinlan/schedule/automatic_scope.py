"""Select the live batch chains that can be replaced by a joint schedule."""

from sqlalchemy import text

from app.core.exceptions import CustomException

from ..production_batch.production_stage import load_mes_order_facts


_LIVE_CHAINS = text("""
    WITH task_members AS (
        SELECT t.id AS task_id, t.batch_id
        FROM public.xinlan_schedule_task t
        WHERE t.tenant_id=:tenant_id AND t.batch_id IS NOT NULL
        UNION
        SELECT task_id, batch_id FROM public.xinlan_schedule_task_batch
        WHERE tenant_id=:tenant_id
    ), live_plans AS (
        SELECT p.id, p.summary, (
            p.status='CONFIRMED' OR p.summary->>'reschedule_required'='true'
            OR p.summary->>'partial_confirm'='true' OR EXISTS (
                SELECT 1 FROM public.xinlan_schedule_change_audit a
                WHERE a.tenant_id=p.tenant_id AND a.plan_id=p.id
                  AND a.change_type='BATCH_SCHEME_CONFIRMED'
            )
        ) AS in_overview
        FROM public.xinlan_schedule_plan p
        WHERE p.tenant_id=:tenant_id AND p.status IN ('CONFIRMED','TRIAL')
    )
    SELECT t.id AS task_id, b.id AS batch_id, b.production_order_id AS order_id,
           b.batch_no, p.in_overview,
           CASE WHEN p.summary ? 'dye_workshops_by_batch'
             THEN p.summary->'dye_workshops_by_batch'->>cast(b.id AS text)
             ELSE p.summary->>'dye_workshop_code'
           END AS workshop_code,
           (b.status NOT IN ('READY','MATERIAL_WAIT','SCHEDULED') OR t.status NOT IN ('PLANNED','SCHEDULED')
            OR b.actual_started_at IS NOT NULL OR b.actual_finished_at IS NOT NULL
            OR EXISTS (
                SELECT 1 FROM public.xinlan_production_report r
                WHERE r.tenant_id=t.tenant_id AND r.is_valid
                  AND (r.task_id=t.id OR r.batch_id=b.id)
            )) AS frozen
    FROM live_plans p
    JOIN public.xinlan_schedule_task t ON t.tenant_id=:tenant_id AND t.plan_id=p.id
    JOIN task_members m ON m.task_id=t.id
    JOIN public.xinlan_production_batch b ON b.tenant_id=t.tenant_id AND b.id=m.batch_id
    WHERE t.status NOT IN ('CANCELLED','CANCELED')
    ORDER BY p.id, t.id, b.id
""")


async def load_automatic_replan_scope(session, tenant_id: str) -> tuple[dict[int, str | None], set[int]]:
    params = {"tenant_id": tenant_id}
    rows = (await session.execute(_LIVE_CHAINS, params)).mappings().all()
    if not rows:
        return {}, set()
    mes_facts = await load_mes_order_facts(session, tenant_id, [row["order_id"] for row in rows])
    protected_task_ids: set[int] = set()
    protected_batch_nos: set[str] = set()
    if await session.scalar(text("SELECT to_regclass('public.xinlan_mes_csv_dispatch') IS NOT NULL")):
        dispatches = (await session.execute(text("""
            SELECT d.batch_no, links.task_id
            FROM public.xinlan_mes_csv_dispatch d
            LEFT JOIN LATERAL (
                SELECT task_id::bigint
                FROM jsonb_array_elements(d.payload) item
                CROSS JOIN LATERAL jsonb_array_elements_text(item->'task_ids') ids(task_id)
            ) links ON true
            WHERE d.tenant_id=:tenant_id AND d.status NOT IN ('INVALIDATED','EXPORTED')
        """), params)).all()
        protected_batch_nos = {batch_no for batch_no, _ in dispatches}
        protected_task_ids = {task_id for _, task_id in dispatches if task_id is not None}

    workshops: dict[int, str | None] = {}
    by_task: dict[int, set[int]] = {}
    frozen: set[int] = set()
    protected_orders = {
        row["order_id"] for row in rows
        if row["task_id"] in protected_task_ids or row["batch_no"] in protected_batch_nos
        or mes_facts.get(row["order_id"], {}).get("mes_withdraw_blocked")
    }
    for row in rows:
        batch_id = row["batch_id"]
        by_task.setdefault(row["task_id"], set()).add(batch_id)
        if row["in_overview"]:
            workshops[batch_id] = row["workshop_code"]
        if row["frozen"] or row["order_id"] in protected_orders:
            frozen.add(batch_id)

    # A confirmed split round is also the unit of withdrawal. Keep the round together
    # when any of its batches belongs to a dispatched or executing shared chain.
    rounds = (await session.execute(text("""
        SELECT DISTINCT ON (a.after_json->>'productionOrderNo', a.after_json->>'round')
               a.change_type, a.after_json
        FROM public.xinlan_schedule_change_audit a
        WHERE a.tenant_id=:tenant_id
          AND a.change_type IN ('BATCH_SCHEME_CONFIRMED','BATCH_SCHEME_ROLLED_BACK')
        ORDER BY a.after_json->>'productionOrderNo', a.after_json->>'round', a.id DESC
    """), params)).all()
    round_batches = [
        {row["id"] for row in snapshot.get("batches", []) if row.get("id") in workshops}
        for event, snapshot in rounds if event == "BATCH_SCHEME_CONFIRMED" and isinstance(snapshot, dict)
    ]
    groups = [*by_task.values(), *round_batches]
    previous_count = -1
    while previous_count != len(frozen):
        previous_count = len(frozen)
        for group in groups:
            if group & frozen:
                frozen.update(group)
    return {batch_id: code for batch_id, code in workshops.items() if batch_id not in frozen}, frozen


async def lock_automatic_replan_scope(
    session, tenant_id: str, batch_ids: set[int], merge_groups: set[frozenset[int]],
) -> None:
    params = {"tenant_id": tenant_id, "batch_ids": sorted(batch_ids)}
    batches = (await session.execute(text("""
        SELECT b.id, b.status, b.actual_started_at, b.actual_finished_at
        FROM public.xinlan_production_batch b
        WHERE b.tenant_id=:tenant_id AND b.id=ANY(:batch_ids)
        ORDER BY b.id FOR UPDATE
    """), params)).mappings().all()
    tasks = (await session.execute(text("""
        SELECT t.id, t.status, m.machine_type, ARRAY(
            SELECT t.batch_id WHERE t.batch_id IS NOT NULL
            UNION SELECT link.batch_id FROM public.xinlan_schedule_task_batch link
            WHERE link.tenant_id=t.tenant_id AND link.task_id=t.id
        ) AS members
        FROM public.xinlan_schedule_task t
        JOIN public.xinlan_schedule_plan p ON p.tenant_id=t.tenant_id AND p.id=t.plan_id
        LEFT JOIN public.xinlan_machine m ON m.tenant_id=t.tenant_id AND m.id=t.machine_id
        WHERE t.tenant_id=:tenant_id AND p.status IN ('TRIAL','CONFIRMED')
          AND t.status NOT IN ('CANCELLED','CANCELED')
          AND (t.batch_id=ANY(:batch_ids) OR EXISTS (
              SELECT 1 FROM public.xinlan_schedule_task_batch link
              WHERE link.tenant_id=t.tenant_id AND link.task_id=t.id AND link.batch_id=ANY(:batch_ids)
          ))
        ORDER BY t.id FOR UPDATE OF t
    """), params)).all()
    if (len(batches) != len(batch_ids)
            or any(b["status"] not in {"READY", "MATERIAL_WAIT", "SCHEDULED"}
                   or b["actual_started_at"] or b["actual_finished_at"] for b in batches)
            or any(status not in {"PLANNED", "SCHEDULED"} or not batch_ids.issuperset(members)
                   for _, status, _, members in tasks)
            or await session.scalar(text("""
                SELECT EXISTS (
                    SELECT 1 FROM public.xinlan_production_report
                    WHERE tenant_id=:tenant_id AND is_valid
                      AND (batch_id=ANY(:batch_ids) OR task_id=ANY(:task_ids))
                )
            """), {**params, "task_ids": [task_id for task_id, _, _, _ in tasks]})):
        raise CustomException(msg="联合排产范围内已有生产实绩、批次状态或共享任务范围发生变化，请刷新后重试", status_code=409)
    if any(
        len(members) > 1 and ("DYE" in (machine_type or "").upper() or "染" in (machine_type or ""))
        and frozenset(members) not in merge_groups
        for _, _, machine_type, members in tasks
    ):
        raise CustomException(msg="联合排产无法保持原合缸成员，请核对相关订单的合缸方案", status_code=409)
