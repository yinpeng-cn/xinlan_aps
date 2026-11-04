"""Calendar aware, component-atomic backward placement on selected machines.

The caller supplies actual machine blockers and route handovers. A shared task
connects its member batches so that a failed placement never moves half a merge.
No reservations or actual execution states are written here.
"""
from collections import defaultdict
from datetime import datetime, time, timedelta, timezone


def due_end(value):
    # ERP promised dates are business dates, with an inclusive Shanghai day.
    zone = timezone(timedelta(hours=8))
    day = value.astimezone(zone).date() if isinstance(value, datetime) else value
    return datetime.combine(day + timedelta(days=1), time.min, zone).astimezone(timezone.utc)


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


def place_backward(tasks, links, batches, operations, relations, now, free_windows, handover):
    """Mutate only wholly feasible components; return explicit fallback reasons.

    free_windows(machine_id, other_tasks) subtracts external fixed reservations,
    exceptions and all tasks outside the component, plus already placed peers.
    Relations use FS/SS/FF/SF and are checked after calendar segmentation; for
    start constraints the search retreats over calendar gaps, not wall duration.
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
            result.update(strategy="FORWARD_FALLBACK", reason="缺少客户交期，保留可行顺排窗口")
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
            segments = latest_segments(free, earliest, latest, seconds)
            if segments and start_limit and segments[0][0] > start_limit:
                # Ending the predecessor at the required start is conservative
                # but always satisfies SS/SF even across non-working periods.
                segments = latest_segments(free, earliest, min(latest, start_limit), seconds)
            if not segments:
                failure = "客户交期前可生产班次不足，保留可行顺排窗口并提示交期风险"
                break
            proposed[key] = (segments[0][0], segments[-1][1], segments)
            # Copy just scheduling fields for peer blockers; originals stay intact.
            from types import SimpleNamespace
            placed.append(SimpleNamespace(id=task.id, machine_id=task.machine_id,
                start_at=segments[0][0], end_at=segments[-1][1], _calendar_segments=segments))
        if failure:
            result.update(strategy="FORWARD_FALLBACK", reason=failure)
        else:
            for key, (start, end, segments) in proposed.items():
                task = by_key[key]
                task.start_at, task.end_at, task._calendar_segments = start, end, segments
        results.append(result)
    return results
