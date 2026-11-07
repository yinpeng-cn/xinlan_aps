"""Calendar aware, component-atomic backward placement on selected machines.

The caller supplies actual machine blockers and route handovers. A shared task
connects its member batches so that a failed placement never moves half a merge.
No reservations or actual execution states are written here.
"""
from collections import defaultdict
from datetime import datetime, time, timedelta, timezone


def due_end(value):
    # Date-only means Shanghai midnight; an explicit time is an exact deadline.
    zone = timezone(timedelta(hours=8))
    if isinstance(value, datetime):
        return (value.replace(tzinfo=zone) if value.tzinfo is None else value).astimezone(timezone.utc)
    return datetime.combine(value, time.min, zone).astimezone(timezone.utc)


def latest_segments(free, earliest, latest, seconds):
    chunks = []
    for start, end in sorted(free, reverse=True):
        start, end = max(start, earliest), min(end, latest)
        if end <= start:
            continue
        take = min(seconds, (end - start).total_seconds())
        chunks.append((end - timedelta(seconds=take), end))
        seconds -= take
        if seconds <= 0:
            return sorted(chunks)
    return None


def planning_calendar_range(batches, now):
    """Stable due-date horizon, including past dates; never clamp it to today."""
    dues = [due_end(b["due_at"]) for b in batches if b.get("due_at")]
    if not dues:
        return now.replace(second=0, microsecond=0), 365 * 24 * 60
    start = min(dues) - timedelta(days=365)
    end = max(dues)
    return start, max(1, int((end - start).total_seconds() // 60))


def place_backward(tasks, links, batches, operations, relations, now, free_windows, handover, *, allow_past=False):
    """Mutate only wholly feasible components; return explicit failure reasons.

    free_windows(machine_id, other_tasks) subtracts external fixed reservations,
    exceptions and all tasks outside the component, plus already placed peers.
    Relations use FS/SS/FF/SF and are checked after calendar segmentation; for
    start constraints the search retreats over calendar gaps, not wall duration.
    Production callers enable allow_past: forecasts become recorded risks while
    the due date remains the anchor. Calendar and physical constraints stay hard.
    """
    by_key = {id(t): t for t in tasks}
    members, by_batch = defaultdict(set), defaultdict(list)
    for task, bid, _quantity in links:
        members[id(task)].add(bid)
        if id(task) not in by_batch[bid]:
            by_batch[bid].append(id(task))
    graph, edges = defaultdict(set), defaultdict(list)
    for bid, keys in by_batch.items():
        keys.sort(key=lambda k: (by_key[k].sequence_no, by_key[k].process_operation_id))
        for a in keys:
            graph[a].update(keys)
        for pred, succ in zip(keys, keys[1:]):
            edges[pred].append((succ, "FS", handover(batches[bid], operations[by_key[succ].process_operation_id])))
        matching = {operations[by_key[k].process_operation_id].operation_id: k for k in keys}
        for relation in relations:
            if relation.route_id != batches[bid]["route_id"]:
                continue
            pred, succ = matching.get(relation.predecessor_operation_id), matching.get(relation.successor_operation_id)
            if pred is not None and succ is not None:
                edges[pred].append((succ, relation.precedence_type or "FS", int(relation.min_lag_minutes or 0)))
    remaining, results = set(by_key), []
    while remaining:
        seed = min(remaining, key=lambda k: (by_key[k].sequence_no, by_key[k].task_no))
        component, todo = set(), [seed]
        while todo:
            key = todo.pop()
            if key not in component:
                component.add(key)
                todo.extend(graph[key] - component)
        remaining -= component
        bids = set().union(*(members[k] for k in component))
        result = {"batch_ids": sorted(bids), "strategy": "BACKWARD", "reason": None}
        if any(not batches[b].get("due_at") for b in bids):
            result.update(strategy="FAILED", reason="缺少客户交期，无法按交期倒排")
            results.append(result)
            continue
        pending, order = set(component), []
        while pending:
            terminal = sorted((k for k in pending if not any(s in pending for s, _, _ in edges[k])),
                              key=lambda k: by_key[k].task_no)
            if not terminal:
                break
            order.extend(terminal)
            pending.difference_update(terminal)
        placed, proposed = [], {}
        failure = "工艺依赖存在循环" if pending else None
        for key in order:
            if failure:
                break
            task = by_key[key]
            earliest = max([now] + [batches[b].get("material_ready_at") or now for b in members[key]])
            step_bounds = [(batches[b].get("earliest_by_step") or {}).get(task.process_operation_id)
                           for b in members[key]]
            # A shared dye task carries the first member's route-step ID. Other
            # members constrain it through the common operation ID instead.
            operation_bounds = [(batches[b].get("earliest_by_operation") or {}).get(
                operations[task.process_operation_id].operation_id) for b in members[key]]
            earliest = max([earliest] + [value for value in step_bounds + operation_bounds if value is not None])
            latest = min(due_end(batches[b]["due_at"]) for b in members[key])
            start_limit = None
            for succ, kind, lag in edges[key]:
                start, end, _ = proposed[succ]
                bound = (start if kind in ("FS", "SS") else end) - timedelta(minutes=lag)
                if kind in ("SS", "SF"):
                    start_limit = min(start_limit, bound) if start_limit else bound
                else:
                    latest = min(latest, bound)
            seconds = sum((e - s).total_seconds() for s, e in
                          (getattr(task, "_calendar_segments", None) or [(task.start_at, task.end_at)]))
            other = [t for t in tasks if id(t) not in component] + placed
            free = free_windows(task.machine_id, other)
            if allow_past:
                # Readiness forecasts are risks against the due-anchored plan,
                # not instructions to move it to today or into a forward plan.
                earliest = min((start for start, _ in free), default=latest)
            segments = latest_segments(free, earliest, latest, seconds)
            if segments and start_limit and segments[0][0] > start_limit:
                # Ending the predecessor at the required start is conservative
                # but always satisfies SS/SF even across non-working periods.
                segments = latest_segments(free, earliest, min(latest, start_limit), seconds)
            if not segments:
                failure = "倒排视界内客户交期前可生产班次不足，请检查工作日历、资源占用和工序衔接"
                break
            proposed[key] = (segments[0][0], segments[-1][1], segments)
            # Copy just scheduling fields for peer blockers; originals stay intact.
            from types import SimpleNamespace
            placed.append(SimpleNamespace(id=task.id, machine_id=task.machine_id,
                start_at=segments[0][0], end_at=segments[-1][1], _calendar_segments=segments))
        if failure:
            result.update(strategy="FAILED", reason=failure)
        else:
            for key, (start, end, segments) in proposed.items():
                task = by_key[key]
                task.start_at, task.end_at, task._calendar_segments = start, end, segments
            if allow_past:
                risks = []
                for bid in sorted(bids):
                    start = min(proposed[k][0] for k in component if bid in members[k])
                    if start < now:
                        risks.append(f"批次 {bid} 按交期倒排的计划时间早于当前时间")
                    ready = batches[bid].get("material_ready_at")
                    if ready and start < ready:
                        risks.append(f"批次 {bid} 按交期倒排的开工早于预计物料就绪时间")
                result["risks"] = risks
        results.append(result)
    return results
