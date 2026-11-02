"""Daily quantity forecast; never substitutes for machine/window readiness checks."""
from collections import defaultdict
from datetime import timedelta

from .beam_lifecycle import beam_release_result


def daily_forecast(beams, tasks, now, days, buffer_minutes):
    by_id = {b.id: b for b in beams}
    types = {b.beam_type or '未指定轴型' for b in beams}
    prepared = []
    unquantified = set()
    for task in tasks:
        ids = set(task.get('beam_ids') or [])
        if task.get('beam_id'):
            ids.add(task['beam_id'])
        ids = {int(i) for i in ids if str(i).isdigit()}
        qty = max(int(task.get('beam_demand_qty') or 0), len(ids))
        if not qty:
            unquantified.add(task['batch_id'])
            continue
        counts = defaultdict(int)
        for beam_id in ids:
            b = by_id.get(beam_id)
            counts[b.beam_type if b and b.beam_type else '未指定轴型'] += 1
        counts['未指定轴型'] += max(0, qty-len(ids))
        for kind, count in counts.items():
            if count:
                types.add(kind)
                prepared.append(dict(task, kind=kind, qty=count))
    unquantified.difference_update(t['batch_id'] for t in prepared)
    releases = {}
    idle = defaultdict(set)
    for b in beams:
        kind = b.beam_type or '未指定轴型'
        if b.status in ('UNKNOWN','MAINTENANCE','SCRAPPED'):
            continue
        if b.status == 'AVAILABLE' and not b.occupancy_is_outsourced:
            idle[kind].add(b.id)
            continue
        release = beam_release_result(b.status, b.expected_off_machine_at, buffer_minutes,
            actual_off_machine_at=b.actual_off_machine_at, expected_return_at=b.expected_return_at,
            actual_return_at=b.actual_return_at, outsourced=b.occupancy_is_outsourced,
            cycle_started_at=b.cycle_started_at, current_cycle_id=b.occupancy_cycle_id,
            event_cycle_id=b.actual_event_cycle_id)
        if release.get('available_at'):
            releases[b.id] = (kind, release['available_at'])
    rows = []
    for offset in range(days):
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)+timedelta(days=offset)
        end = start+timedelta(days=1)
        begin = max(start, now)
        for kind in sorted(types):
            active = [t for t in prepared if t['kind']==kind and t['start_at']<end and t['end_at']>begin]
            points = {begin}
            points.update(t['start_at'] for t in active if begin<=t['start_at']<end)
            points.update(t['end_at'] for t in active if begin<=t['end_at']<end)
            points.update(at for k, at in releases.values() if k==kind and begin<=at<end)
            def supply(at):
                pool=set(idle[kind])
                pool.update(i for i,(k,release) in releases.items() if k==kind and release<=at)
                # A beam physically serving this batch can continue its own
                # planned operations without requiring another empty beam.
                for task in active:
                    if task['start_at']<=at<task['end_at']:
                        ids=set(task.get('beam_ids') or [])|{task.get('beam_id')}
                        for i in ids:
                            b=by_id.get(int(i)) if str(i).isdigit() else None
                            if b and b.beam_type==kind and b.status in ('DYEING','FULL','MOUNTING','OCCUPIED') and getattr(b,'current_batch_id',None)==task['batch_id']:
                                pool.add(b.id)
                return len(pool)
            samples = []
            for at in sorted(points):
                batches = {}
                for task in active:
                    if task['start_at']<=at<task['end_at']:
                        prior = batches.setdefault(task['batch_id'], [0, False, set()])
                        prior[0] = max(prior[0], task['qty'])
                        prior[1] |= task['lock_state']=='LOCKED'
                        for i in set(task.get('beam_ids') or [])|{task.get('beam_id')}:
                            b=by_id.get(int(i)) if str(i).isdigit() else None
                            if b and b.beam_type==kind:
                                prior[2].add(b.id)
                locked = sum(max(q,len(ids)) for q, fixed, ids in batches.values() if fixed)
                pending = sum(max(q,len(ids)) for q, fixed, ids in batches.values() if not fixed)
                available = supply(at)
                gap = None if kind=='未指定轴型' else max(0, locked+pending-available)
                samples.append((gap or 0, locked+pending, at, locked, pending, available))
            gap, _, at, locked, pending, available = max(samples, key=lambda x:(x[0],x[1]))
            rows.append(dict(date=start.date().isoformat(), beam_type=kind,
                opening_available=supply(begin),
                expected_release=sum(1 for k, release in releases.values() if k==kind and begin<release<end),
                locked_demand=locked, pending_demand=pending, expected_available=available,
                gap=None if kind=='未指定轴型' or unquantified else gap, critical_at=at.isoformat(),
                suggestion='部分批次需求根数缺失，完整缺口待确认' if unquantified else '轴型待确认' if kind=='未指定轴型' else
                    '调整时窗、拆批错峰或核实可调拨织轴' if gap else '数量估算无缺口，仍需校验兼容及具体时窗'))
    return dict(daily_rows=rows, unquantified_batches=len(unquantified),
                methodology='按台账空轴、含周转缓冲的释放时间和已登记任务计算；已为同批次实际占用的轴计入该批次可续用供给。同批次多工序不重复计数。数量预测不替代目标织机齐套校验。')
