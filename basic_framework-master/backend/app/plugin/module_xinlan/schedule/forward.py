"""Rebuild feasible forward windows after a due-date backward-placement failure.

No database writes. Shared-task components are placed atomically; calendar gaps
are not processing time. Callers still validate dependencies and reserve resources.
"""
from collections import defaultdict
from datetime import timedelta
from types import SimpleNamespace

from .backward import due_end


def earliest_segments(free, earliest, seconds):
    chunks = []
    if seconds <= 0:
        return None
    for start, end in sorted(free):
        start = max(start, earliest)
        if end <= start:
            continue
        take = min(seconds, (end - start).total_seconds())
        chunks.append((start, start + timedelta(seconds=take)))
        seconds -= take
        if seconds <= 0:
            return chunks
    return None


def place_forward(tasks, links, batches, operations, relations, now, free_windows, handover, batch_ids):
    by_key = {id(t): t for t in tasks}
    members, by_batch = defaultdict(set), defaultdict(set)
    for task, bid, _quantity in links:
        members[id(task)].add(bid)
        by_batch[bid].add(id(task))
    graph, incoming = defaultdict(set), defaultdict(list)
    for bid, keys in by_batch.items():
        stages = defaultdict(list)
        for key in keys:
            graph[key].update(keys)
            task = by_key[key]
            op = operations[task.process_operation_id]
            stages[getattr(op, 'seq_no', task.sequence_no)].append(key)
        ordered = [stages[seq] for seq in sorted(stages)]
        for before, after in zip(ordered, ordered[1:]):
            for pred in before:
                for succ in after:
                    op = operations[by_key[succ].process_operation_id]
                    incoming[succ].append((pred, 'FS', handover(batches[bid], op)))
        matching = defaultdict(list)
        for key in keys:
            matching[operations[by_key[key].process_operation_id].operation_id].append(key)
        for relation in relations:
            if relation.route_id != batches[bid]['route_id']:
                continue
            for pred in matching[relation.predecessor_operation_id]:
                for succ in matching[relation.successor_operation_id]:
                    incoming[succ].append((pred, relation.precedence_type or 'FS', int(relation.min_lag_minutes or 0)))
    remaining, results = set(by_key), []
    while remaining:
        seed = min(remaining, key=lambda key: (by_key[key].sequence_no, by_key[key].task_no))
        component, todo = set(), [seed]
        while todo:
            key = todo.pop()
            if key not in component:
                component.add(key)
                todo.extend(graph[key] - component)
        remaining -= component
        bids = set().union(*(members[key] for key in component))
        if not bids.intersection(batch_ids):
            continue
        pending, proposed, placed = set(component), {}, []
        failure = None
        while pending:
            ready = sorted((key for key in pending if all(pred in proposed for pred, _, _ in incoming[key])),
                           key=lambda key: (by_key[key].sequence_no, by_key[key].task_no))
            if not ready:
                failure = '工艺依赖存在循环，无法形成可执行顺排窗口'
                break
            for key in ready:
                task = by_key[key]
                op = operations[task.process_operation_id]
                earliest = max([now] + [batches[bid].get('material_ready_at') or now for bid in members[key]])
                bounds = [(batches[bid].get('earliest_by_step') or {}).get(task.process_operation_id)
                          for bid in members[key]]
                bounds += [(batches[bid].get('earliest_by_operation') or {}).get(op.operation_id)
                           for bid in members[key]]
                earliest = max([earliest] + [value for value in bounds if value is not None])
                finish_limit = None
                for pred, kind, lag in incoming[key]:
                    start, end, _ = proposed[pred]
                    bound = (end if kind in {'FS', 'FF'} else start) + timedelta(minutes=lag)
                    if kind in {'FS', 'SS'}:
                        earliest = max(earliest, bound)
                    elif kind in {'FF', 'SF'}:
                        finish_limit = max(finish_limit, bound) if finish_limit else bound
                    else:
                        failure = '不支持的工艺依赖类型，无法形成可执行顺排窗口'
                        break
                if failure:
                    break
                seconds = sum((end-start).total_seconds() for start, end in
                              (getattr(task, '_calendar_segments', None) or [(task.start_at, task.end_at)]))
                peers = [t for t in tasks if id(t) not in component] + placed
                free = free_windows(task.machine_id, peers)
                segments = earliest_segments(free, earliest, seconds)
                if segments and finish_limit and segments[-1][1] < finish_limit:
                    segments = earliest_segments(free, max(earliest, finish_limit-timedelta(seconds=seconds)), seconds)
                if not segments:
                    failure = '当前资源日历内无足够可用班次，无法形成可执行顺排窗口'
                    break
                proposed[key] = (segments[0][0], segments[-1][1], segments)
                placed.append(SimpleNamespace(id=task.id, machine_id=task.machine_id,
                    start_at=segments[0][0], end_at=segments[-1][1], _calendar_segments=segments))
                pending.remove(key)
            if failure:
                break
        result = dict(batch_ids=sorted(bids), strategy='FAILED' if failure else 'FORWARD', reason=failure)
        if not failure:
            result['due_risk'] = any(batches[bid].get('due_at') and proposed[key][1] > due_end(batches[bid]['due_at'])
                                     for key in component for bid in members[key])
            result['reason'] = '交期前倒排未满足，已重新计算可执行顺排窗口；存在交期风险' if result['due_risk'] else '已重新计算可执行顺排窗口'
            for key, (start, end, segments) in proposed.items():
                task = by_key[key]
                task.start_at, task.end_at, task._calendar_segments = start, end, segments
        results.append(result)
    return results
