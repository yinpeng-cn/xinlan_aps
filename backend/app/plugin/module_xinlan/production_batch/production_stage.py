"""Order stage and dispatch facts derived from stored production records."""
from sqlalchemy import text

_PRODUCTION_STAGE_SQL = text("""
WITH selected_orders AS (
    SELECT id, quantity FROM public.xinlan_production_order
    WHERE tenant_id = :tenant_id AND id = ANY(:order_ids)
), members AS (
    SELECT id AS task_id, batch_id FROM public.xinlan_schedule_task
    WHERE tenant_id = :tenant_id AND batch_id IS NOT NULL
    UNION
    SELECT task_id, batch_id FROM public.xinlan_schedule_task_batch WHERE tenant_id = :tenant_id
), facts AS (
    SELECT t.id AS task_id, t.status, p.status AS plan_status,
           b.id AS batch_id, b.production_order_id, b.quantity,
           op.operation_code, op.operation_name
    FROM members m
    JOIN public.xinlan_schedule_task t ON t.id=m.task_id AND t.tenant_id=:tenant_id
    JOIN public.xinlan_production_batch b ON b.id=m.batch_id AND b.tenant_id=:tenant_id
    JOIN selected_orders s ON s.id=b.production_order_id
    LEFT JOIN public.xinlan_schedule_plan p ON p.id=t.plan_id AND p.tenant_id=:tenant_id
    LEFT JOIN public.xinlan_process_operation pop ON pop.id=t.process_operation_id AND pop.tenant_id=:tenant_id
    LEFT JOIN public.xinlan_operation op ON op.id=pop.operation_id AND op.tenant_id=:tenant_id
    WHERE upper(coalesce(t.status,'')) NOT IN ('CANCELLED','CANCELED')
      AND upper(coalesce(b.status,'')) NOT IN ('CANCELLED','CANCELED')
      AND upper(coalesce(p.status,'')) NOT IN ('CANCELLED','CANCELED')
), member_totals AS (
    SELECT m.task_id, sum(b.quantity) AS quantity
    FROM members m
    JOIN public.xinlan_production_batch b ON b.id=m.batch_id AND b.tenant_id=:tenant_id
    WHERE m.task_id IN (SELECT task_id FROM facts)
      AND upper(coalesce(b.status,'')) NOT IN ('CANCELLED','CANCELED')
    GROUP BY m.task_id
), reports AS (
    SELECT DISTINCT ON (r.task_id) r.task_id, greatest(coalesce(r.good_qty,0),0) AS good_qty
    FROM public.xinlan_production_report r
    WHERE r.tenant_id=:tenant_id AND r.is_valid=TRUE
      AND r.task_id IN (SELECT task_id FROM facts)
    ORDER BY r.task_id,r.reported_at DESC,r.id DESC
), batch_weave AS (
    SELECT f.production_order_id,f.batch_id,
           max(least(f.quantity,coalesce(r.good_qty,0)*f.quantity/nullif(mt.quantity,0))) AS quantity
    FROM facts f JOIN member_totals mt ON mt.task_id=f.task_id
    LEFT JOIN reports r ON r.task_id=f.task_id
    WHERE lower(coalesce(f.operation_code,'')) LIKE '%weav%'
       OR coalesce(f.operation_name,'') LIKE '%织%'
    GROUP BY f.production_order_id,f.batch_id
), stages AS (
    SELECT f.production_order_id,
       count(DISTINCT f.task_id) FILTER (
         WHERE upper(f.status) IN ('RUNNING','IN_PROGRESS','STARTED','COMPLETED','DONE')
            OR r.task_id IS NOT NULL) AS execution_count,
       count(DISTINCT f.task_id) FILTER (
         WHERE f.plan_status='CONFIRMED' OR upper(f.status)='SCHEDULED') AS formal_task_count,
       count(DISTINCT f.task_id) FILTER (
         WHERE f.plan_status IN ('TRIAL','DRAFT') AND upper(f.status)<>'SCHEDULED') AS trial_task_count
    FROM facts f LEFT JOIN reports r ON r.task_id=f.task_id GROUP BY f.production_order_id
)
SELECT s.id AS production_order_id,s.quantity AS order_quantity,
       coalesce((SELECT sum(w.quantity) FROM batch_weave w WHERE w.production_order_id=s.id),0)
         AS actual_weave_completed_qty,
       coalesce(t.execution_count,0) AS execution_count,
       coalesce(t.formal_task_count,0) AS formal_task_count,
       coalesce(t.trial_task_count,0) AS trial_task_count,
       EXISTS (SELECT 1 FROM public.xinlan_schedule_lock_event e
               JOIN public.xinlan_production_batch b ON b.tenant_id=e.tenant_id AND b.id=e.batch_id
               WHERE e.tenant_id=:tenant_id AND b.production_order_id=s.id
                 AND e.reason_code='CHAIN_WITHDRAWN') AS has_withdrawal,
       (SELECT count(*) FROM public.xinlan_production_batch b
        WHERE b.tenant_id=:tenant_id AND b.production_order_id=s.id
          AND upper(b.status)='SCHEDULED') AS scheduled_batch_count
FROM selected_orders s LEFT JOIN stages t ON t.production_order_id=s.id
""")


def production_stage_from_facts(facts: dict) -> str:
    quantity = facts.get("order_quantity") or 0
    if quantity > 0 and (facts.get("actual_weave_completed_qty") or 0) >= quantity:
        return "待出货"
    if facts.get("execution_count"):
        return "生产中"
    if facts.get("formal_task_count"):
        return "已排产"
    if facts.get("trial_task_count"):
        return "排程中"
    if facts.get("scheduled_batch_count"):
        return "排产中"
    return "待排产" if facts.get("has_withdrawal") else "待确认"


async def load_mes_order_facts(session, tenant_id: str, order_ids: list[int]) -> dict[int, dict]:
    if not order_ids:
        return {}
    # The MES tables are installed separately from the base production schema.
    has_dispatch, has_erp_rows = (await session.execute(text("""
        SELECT to_regclass('public.xinlan_mes_csv_dispatch') IS NOT NULL,
               to_regclass('public.xinlan_mes_erp_sequence') IS NOT NULL
    """))).one()
    sent_checks = ["FALSE"]
    sending_check = "FALSE"
    if has_dispatch:
        sent_checks.append("""
            EXISTS (
                SELECT 1 FROM public.xinlan_mes_csv_dispatch d
                WHERE d.tenant_id=b.tenant_id AND d.batch_no=b.batch_no
                  AND d.status IN ('SENT','WAITING_RECEIPT','PARTIAL','RECEIVED','RUNNING','COMPLETED')
            )
        """)
        sending_check = """
            EXISTS (
                SELECT 1 FROM public.xinlan_mes_csv_dispatch d
                WHERE d.tenant_id=b.tenant_id AND d.batch_no=b.batch_no AND d.status='SENDING'
            )
        """
    if has_erp_rows:
        sent_checks.append("""
            EXISTS (
                SELECT 1 FROM public.xinlan_mes_erp_sequence e
                WHERE e.tenant_id=b.tenant_id AND e.batch_no=b.batch_no
            )
        """)
    if not has_dispatch and not has_erp_rows:
        return {}
    result = await session.execute(text(f"""
        SELECT b.production_order_id,
               bool_or({" OR ".join(sent_checks)}) AS dispatched,
               bool_or({sending_check}) AS sending
        FROM public.xinlan_production_batch b
        WHERE b.tenant_id=:tenant_id AND b.production_order_id=ANY(:order_ids)
        GROUP BY b.production_order_id
    """), {"tenant_id": tenant_id, "order_ids": sorted(set(order_ids))})
    return {
        order_id: {"mes_dispatched": dispatched, "mes_withdraw_blocked": dispatched or sending}
        for order_id, dispatched, sending in result
    }


async def load_production_stage_facts(session, tenant_id: str, order_ids: list[int]) -> dict[int, dict]:
    if not order_ids:
        return {}
    params = {
        "tenant_id": tenant_id, "order_ids": sorted(set(order_ids)),
    }
    result = await session.execute(_PRODUCTION_STAGE_SQL, params)
    records = {}
    for row in result.mappings().all():
        facts = dict(row)
        facts["production_stage"] = production_stage_from_facts(facts)
        records[int(facts["production_order_id"])] = facts
    if records:
        mes_facts = await load_mes_order_facts(session, tenant_id, order_ids)
        for order_id, facts in records.items():
            facts.update(mes_facts.get(order_id, {"mes_dispatched": False, "mes_withdraw_blocked": False}))
    return records
