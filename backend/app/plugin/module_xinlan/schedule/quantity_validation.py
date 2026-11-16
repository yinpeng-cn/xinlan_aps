"""Read-only, Decimal quantity conservation checks shared by all write gates.

Caller must flush pending ORM changes and hold affected plan/task/batch locks in
the SAME transaction as the subsequent write. This module never commits or locks.
Legacy direct-batch inference requires explicit plan.summary.quantity_validation
.legacy_direct_batch_full=true, and is allowed only for wholly linkless plans.
There is no independent task execution-quantity column: M:N allocations define
that quantity; this check cannot validate an external MES total not stored here.
"""

from collections import defaultdict
from decimal import Decimal, InvalidOperation
from types import SimpleNamespace

from sqlalchemy import text

from app.core.exceptions import CustomException

CANCELLED = {"CANCELLED", "CANCELED", "已取消", "REPLACED", "SUPERSEDED"}
# Numbered-machine quantity checks only. Manual workshop steps have their
# own full-route planned quantity/window validation in dependency_validation.
from .logical_operations import MACHINELESS_CODES
UNSCHEDULED_OPERATION_CODES = MACHINELESS_CODES | {"OP-108"}


def _decimal(value):
    try:
        value = Decimal(str(value))
        return value if value.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def evaluate_quantities(plan, batches, operations, tasks, links, batch_ids=None):
    """Pure evaluator. Each issue includes code, batch_id, task_id, detail.

    Expand a requested subset transitively through shared tasks; validate every
    affected member's entire necessary route, not merely the shared operation.
    Route steps use their IDs, with unique operation_id equivalence for merges
    across distinct routes. Repeated operations require an exact step match.
    """
    issues = []

    def issue(code, batch_id=None, task_id=None, **values):
        issues.append(dict(code=code, batch_id=batch_id, task_id=task_id, **values))

    if not plan or str(plan.get("status", "")).upper() in CANCELLED:
        issue("INVALID_PLAN", detail="排产方案不存在或已取消")
        return issues
    active = {t["id"]: t for t in tasks if str(t.get("status", "")).upper() not in CANCELLED}
    by_task = defaultdict(list)
    for link in links:
        if link["task_id"] in active:
            by_task[link["task_id"]].append(link)
    members = {tid: {l["batch_id"] for l in by_task[tid]} | {t.get("batch_id")}
               for tid, t in active.items()}
    scope = set(batch_ids) if batch_ids is not None else set().union(set(), *members.values())
    scope.discard(None)
    while True:
        enlarged = scope | set().union(set(), *(m for m in members.values() if m & scope))
        enlarged.discard(None)
        if enlarged == scope:
            break
        scope = enlarged
    if not scope:
        if batch_ids is None or batch_ids:
            issue("NO_BATCHES", detail="方案没有可校验的有效生产批次")
        return issues
    batch_map = {b["id"]: b for b in batches}
    required = defaultdict(list)
    route_steps = defaultdict(list)
    legacy_steps = defaultdict(dict)
    for op in operations:
        if str(op.get('status','')).upper() == 'ACTIVE':
            route_steps[op['route_id']].append(op)
        if (str(op.get("status", "")).upper() == "ACTIVE"
                and op.get("operation_code") not in UNSCHEDULED_OPERATION_CODES):
            required[op["route_id"]].append(op)
    legacy = ((plan.get("summary") or {}).get("quantity_validation") or {}).get("legacy_direct_batch_full") is True
    legacy = legacy and not links and not any(t.get("has_any_link") for t in tasks)
    totals = defaultdict(Decimal)
    seen = set()
    for tid, task in active.items():
        if not members[tid] & scope:
            continue
        allocations = by_task[tid]
        if not allocations:
            if legacy:
                b = batch_map.get(task.get("batch_id"))
                allocations = [dict(task_id=tid, batch_id=task.get("batch_id"), quantity=(b or {}).get("quantity"))]
            else:
                issue("MISSING_TASK_BATCH_LINK", task.get("batch_id"), tid,
                      detail="任务缺少批次数量关联；历史直接批次兼容需显式标记且整方案无关联")
                continue
        elif task.get("batch_id") is not None and task["batch_id"] not in {l["batch_id"] for l in allocations}:
            issue("MISSING_PRIMARY_BATCH_LINK", task["batch_id"], tid, detail="任务主批次不在分摊关联中")
        for link in allocations:
            bid = link["batch_id"]
            if bid not in scope:
                continue
            identity = (tid, bid)
            if identity in seen:
                issue("DUPLICATE_TASK_BATCH_LINK", bid, tid, detail="同一任务与批次存在重复数量关联")
            seen.add(identity)
            qty = _decimal(link.get("quantity"))
            if qty is None or qty <= 0:
                issue("INVALID_ALLOCATION", bid, tid, detail="工序分摊数量必须为有限正数")
                continue
            batch = batch_map.get(bid)
            if not batch:
                issue("INVALID_BATCH", bid, tid, detail="关联批次不存在于当前租户")
                continue
            steps = required[batch["route_id"]]
            matches = [o for o in steps if o["id"] == task.get("process_operation_id")]
            if not matches:
                matches = [o for o in steps if o["operation_id"] == task.get("operation_id")]
            if not matches:
                # Older formal/trial plans can contain standalone workshop or
                # sizing tasks. Validate their route identity and quantities;
                # absence of these tasks in new plans is not a missing step.
                optional=[o for o in route_steps[batch['route_id']]
                          if o.get('operation_code') in UNSCHEDULED_OPERATION_CODES]
                matches=[o for o in optional if o['id']==task.get('process_operation_id')]
                if not matches:
                    matches=[o for o in optional if o['operation_id']==task.get('operation_id')]
                if len(matches)==1:
                    legacy_steps[bid][matches[0]['id']]=matches[0]
            if len(matches) != 1:
                issue("INVALID_OPERATION", bid, tid, detail="任务不对应批次唯一必要工序")
                continue
            totals[(bid, matches[0]["id"])] += qty
    for bid in sorted(scope):
        batch = batch_map.get(bid)
        if not batch or str(batch.get("status", "")).upper() in CANCELLED:
            issue("INVALID_BATCH", bid, detail="生产批次不存在于当前租户或已取消")
            continue
        qty = _decimal(batch.get("quantity"))
        if qty is None or qty <= 0:
            issue("INVALID_BATCH_QUANTITY", bid, detail="批次数量必须为有限正数")
            continue
        steps = required[batch["route_id"]]
        if not steps:
            issue("MISSING_REQUIRED_OPERATIONS", bid, detail="批次没有有效必要排程工序")
        for op in steps + list(legacy_steps[bid].values()):
            actual = totals[(bid, op["id"])]
            if actual != qty:
                issue("OPERATION_QUANTITY_MISMATCH", bid,
                      process_operation_id=op["id"], expected_quantity=str(qty), actual_quantity=str(actual),
                      detail=f"批次 {batch.get('batch_no', bid)} 工序 {op['id']} 应加工 {qty}，关联加工量 {actual}")
    return issues


async def validate_plan_quantities(session, tenant_id, plan_id, batch_ids=None) -> list[dict]:
    """Return hard issues, expanding batch_ids to all shared-task members.

    No writes/commit. None validates the whole plan; [] explicitly checks nothing.
    A missing/cancelled plan is still rejected. Values are JSON serializable.
    """
    params = dict(tenant_id=tenant_id, plan_id=plan_id)
    plan = (await session.execute(text("SELECT id,status,summary FROM public.xinlan_schedule_plan WHERE tenant_id=:tenant_id AND id=:plan_id"), params)).mappings().first()
    if not plan:
        return evaluate_quantities(None, [], [], [], [], batch_ids)
    tasks = (await session.execute(text("""
        SELECT t.id,t.batch_id,t.process_operation_id,t.status,po.operation_id,
               EXISTS(SELECT 1 FROM public.xinlan_schedule_task_batch x WHERE x.task_id=t.id) AS has_any_link
        FROM public.xinlan_schedule_task t
        LEFT JOIN public.xinlan_process_operation po ON po.tenant_id=t.tenant_id AND po.id=t.process_operation_id
        WHERE t.tenant_id=:tenant_id AND t.plan_id=:plan_id
        """), params)).mappings().all()
    links = (await session.execute(text("""
        SELECT tb.task_id,tb.batch_id,tb.quantity FROM public.xinlan_schedule_task_batch tb
        JOIN public.xinlan_schedule_task t ON t.tenant_id=tb.tenant_id AND t.id=tb.task_id
        WHERE t.tenant_id=:tenant_id AND t.plan_id=:plan_id
        """), params)).mappings().all()
    ids = {t["batch_id"] for t in tasks} | {l["batch_id"] for l in links} | set(batch_ids or [])
    ids.discard(None)
    params["ids"] = sorted(ids)
    batches = (await session.execute(text("SELECT id,batch_no,route_id,quantity,status,production_order_id FROM public.xinlan_production_batch WHERE tenant_id=:tenant_id AND id=ANY(CAST(:ids AS bigint[]))"), params)).mappings().all()
    params["routes"] = sorted({b["route_id"] for b in batches})
    operations = (await session.execute(text("""
        SELECT po.id,po.route_id,po.operation_id,po.status,o.operation_code
        FROM public.xinlan_process_operation po
        LEFT JOIN public.xinlan_operation o ON o.tenant_id=po.tenant_id AND o.id=po.operation_id
        WHERE po.tenant_id=:tenant_id AND po.route_id=ANY(CAST(:routes AS bigint[]))
        """), params)).mappings().all()
    # Follow the generator's fixed numbered-machine scope. Workshop route
    # steps still participate in formal logical window/precedence validation.
    # Runtime import avoids a module cycle with schedule.service's assert import.
    from .service import ScheduleService
    by_route = defaultdict(list)
    for operation in operations:
        if operation['status'] == 'ACTIVE':
            by_route[operation['route_id']].append(SimpleNamespace(**dict(operation)))
    scheduled = await ScheduleService._drop_unscheduled_operations(session, tenant_id, dict(by_route))
    necessary_ids = {operation.id for route in scheduled.values() for operation in route}
    operations = [operation for operation in operations if operation['id'] in necessary_ids
                  or operation.get('operation_code') in UNSCHEDULED_OPERATION_CODES]
    issues = evaluate_quantities(dict(plan), batches, operations, tasks, links, batch_ids)
    from ..production_batch.quantity_budget import order_budget_issues
    orders = {batch['production_order_id'] for batch in batches if batch.get('production_order_id') is not None}
    issues.extend(await order_budget_issues(session, tenant_id, orders))
    return issues


async def assert_plan_quantities(session, tenant_id, plan_id, batch_ids=None):
    """Raise before any release/status write. Caller owns transaction/row locks."""
    issues = await validate_plan_quantities(session, tenant_id, plan_id, batch_ids)
    if issues:
        raise CustomException(msg="数量守恒校验失败：" + "；".join(i["detail"] for i in issues[:8]),
                              status_code=400, data={"quantity_issues": issues})
