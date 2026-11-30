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


def _gap_overlaps_working(gap_start, gap_end, working):
    for start, end in working:
        if start < gap_end and gap_start < end:
            return True
    return False


def working_blocks(free, working):
    """把空闲片段按“会被别的活打断”切块，返回 [(块起, 块止, 块内日历片段)]。

    一个任务不能被别的任务从中间打断：两段空闲之间若隔着"本可以上班却已被占用"的
    时间，说明那里排着别的活，必须断成两块。只隔着夜班或停产日的两段仍算同一块。
    """
    blocks: list[list] = []
    for start, end in sorted(free):
        if blocks and not _gap_overlaps_working(blocks[-1][1], start, working):
            blocks[-1][1] = max(blocks[-1][1], end)
            blocks[-1][2].append((start, end))
        else:
            blocks.append([start, end, [(start, end)]])
    return [(start, end, pieces) for start, end, pieces in blocks]


def _seconds(pieces):
    return sum((end - start).total_seconds() for start, end in pieces)


def contiguous_pieces(pieces, working, seconds, *, latest_first: bool, strict=False):
    """优先取能整段装下任务的块；夜班只拉长外壳，仍按日历片段逐段填充。"""
    if working is None and not strict:
        return pieces
    blocks = working_blocks(pieces, working) if working is not None else [
        (start, end, [(start, end)]) for start, end in sorted(pieces)
    ]
    fitting = [block for block in blocks if _seconds(block[2]) >= seconds]
    if not fitting:
        return [] if strict else pieces
    return (fitting[-1] if latest_first else fitting[0])[2]


def _fill_backwards(pieces, seconds):
    chunks = []
    for start, end in sorted(pieces, reverse=True):
        take = min(seconds, (end - start).total_seconds())
        chunks.append((end - timedelta(seconds=take), end))
        seconds -= take
        if seconds <= 0:
            return sorted(chunks)
    return None


def latest_segments(free, earliest, latest, seconds, working=None, strict=False):
    pieces = [(max(start, earliest), min(end, latest)) for start, end in free]
    pieces = [(start, end) for start, end in pieces if end > start]
    return _fill_backwards(contiguous_pieces(pieces, working, seconds, latest_first=True, strict=strict), seconds)


def planning_calendar_range(batches, now, *, anchor="due", allow_past=True):
    """Horizon for the chosen anchor; past dates stay available under `due`.

    贴交期倒排要把链路放进交期之前、甚至已经过去的窗口，所以视界覆盖到最晚交期，
    身前留一年。尽早开工只会从当下往后长，因此视界改为从当下起、身后留同样一年
    余量——不留余量的话，产能不够的链路会在日历末尾找不到班次而直接判失败。
    """
    dues = [due_end(b["due_at"]) for b in batches if b.get("due_at")]
    if not dues:
        return now.replace(second=0, microsecond=0), 365 * 24 * 60
    if anchor == "asap" or not allow_past:
        start = now.replace(second=0, microsecond=0)
        end = max(max(dues), now) + timedelta(days=365)
        return start, max(1, int((end - start).total_seconds() // 60))
    start = min(dues) - timedelta(days=365)
    end = max(dues)
    return start, max(1, int((end - start).total_seconds() // 60))


def place_backward(tasks, links, batches, operations, relations, now, free_windows, handover, *,
                   allow_past=False, working=None, effective_due_by_task=None, task_free_windows=None,
                   strict_windows=None):
    """Mutate only wholly feasible components; return explicit failure reasons.

    free_windows(machine_id, other_tasks) subtracts external fixed reservations,
    exceptions and all tasks outside the component, plus already placed peers.
    working(machine_id) returns that machine's calendar-usable spans so a task
    prefers a stretch the machine can work through without another job cutting
    it in half. Relations use FS/SS/FF/SF and are checked after calendar
    segmentation; for start constraints the search retreats over calendar gaps,
    not wall duration.
    When past placement is disabled, callers may fall back to a forward plan
    and record a due-date risk instead of creating an unexecutable schedule.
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
            effective_due = (effective_due_by_task or {}).get(key)
            latest = effective_due or min(due_end(batches[b]["due_at"]) for b in members[key])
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
            free = (task_free_windows(task, other) if task_free_windows
                    else free_windows(task.machine_id, other))
            spans = None if working is None else working(task.machine_id)
            if allow_past:
                # Readiness forecasts are risks against the due-anchored plan,
                # not instructions to move it to today or into a forward plan.
                earliest = min((start for start, _ in free), default=latest)
            strict_blocks = strict_windows(task, other) if strict_windows else []
            strict = bool(strict_blocks)
            grouping_spans = spans + strict_blocks if spans is not None and strict else spans
            segments = latest_segments(free, earliest, latest, seconds, working=grouping_spans, strict=strict)
            if segments and start_limit and segments[0][0] > start_limit:
                # Ending the predecessor at the required start is conservative
                # but always satisfies SS/SF even across non-working periods.
                segments = latest_segments(free, earliest, min(latest, start_limit), seconds, working=grouping_spans, strict=strict)
            if not segments:
                failure = "倒排视界内客户交期前可生产班次不足，请检查工作日历、资源占用和工序衔接"
                break
            proposed[key] = (segments[0][0], segments[-1][1], segments)
            # Copy just scheduling fields for peer blockers; originals stay intact.
            from types import SimpleNamespace
            placed.append(SimpleNamespace(id=task.id, machine_id=task.machine_id,
                start_at=segments[0][0], end_at=segments[-1][1], _calendar_segments=segments,
                _dye_colors=getattr(task, '_dye_colors', frozenset())))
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
