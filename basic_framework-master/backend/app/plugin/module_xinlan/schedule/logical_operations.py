"""Plan and validate workshop operations which do not reserve numbered machines.

These are planned windows and planned batch quantities, never execution feedback.
The fixed scope does not depend on product-machine mapping maintenance.
"""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

MACHINELESS_CODES = frozenset({'OP-105', 'OP-106', 'OP-109', 'OP-110'})


def logical_leads(route, quantity, minutes):
    """Minimum planned lead before each machine step; no device lookup."""
    pending, gaps = 0, {}
    for op in sorted(route, key=lambda o: (o['seq_no'], o['id'])):
        code = op['operation_code']
        if code == 'OP-108':
            continue
        if code in MACHINELESS_CODES:
            pending += minutes(SimpleNamespace(**dict(op)), Decimal(str(quantity)))
            pending += max(0, int(op['min_transfer_minutes'] or 0))
        else:
            gaps[op['id']] = pending + max(0, int(op['min_transfer_minutes'] or 0))
            pending = 0
    return gaps


def logical_windows(batches, operations, machine_steps, minutes, *, readiness_as_risk=False):
    windows, issues = [], []
    for batch in batches:
        route = sorted((o for o in operations if o['route_id'] == batch['route_id']),
                       key=lambda o: (o['seq_no'], o['id']))
        own = [r for r in machine_steps if r['batch_id'] == batch['id']]
        cursor = None
        next_transfer = 0
        for op in reversed(route):
            actual = [r for r in own if r['step_id'] == op['id']]
            if actual:
                cursor = min(r['start_at'] for r in actual)
                next_transfer = max(0, int(op['min_transfer_minutes'] or 0))
                continue
            if op['operation_code'] not in MACHINELESS_CODES:
                continue
            if cursor is None:
                issues.append(f"批次 {batch['id']} 工序 {op['id']} 缺少后续排程锚点")
                continue
            duration = minutes(SimpleNamespace(**dict(op)), Decimal(str(batch['quantity'])))
            end = cursor - timedelta(minutes=next_transfer)
            start = end - timedelta(minutes=duration)
            earliest = batch.get('material_ready_at')
            risk = None
            if earliest and start < earliest:
                risk = f"批次 {batch['id']} 工序 {op['id']} 早于原纱可用时间"
                if not readiness_as_risk:
                    issues.append(risk)
            windows.append(dict(batch_id=batch['id'], route_id=batch['route_id'], step_id=op['id'],
                operation_id=op['operation_id'], operation_code=op['operation_code'], seq_no=op['seq_no'],
                start_at=start, end_at=end, handover_minutes=max(0, int(op['min_transfer_minutes'] or 0)),
                quantity=str(batch['quantity']), source='ROUTE_STANDARD_PLANNED',
                execution_status=None, machine_id=None, readiness_risk=risk))
            cursor, next_transfer = start, max(0, int(op['min_transfer_minutes'] or 0))
    return windows, issues
