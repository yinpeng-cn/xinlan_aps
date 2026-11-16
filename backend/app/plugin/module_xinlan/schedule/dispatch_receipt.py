"""Read-only database reservation facts for dispatch preflight, not MES receipts."""
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import text


TASK_SQL = """
SELECT DISTINCT b.batch_no, t.id AS task_id, t.plan_id, t.status AS task_status,
       t.lock_state, p.status AS plan_status, t.start_at, t.end_at,
       t.beam_demand_qty, t.reed_specification, t.reed_required_qty,
       m.machine_code, op.operation_name,
       ARRAY_REMOVE(ARRAY[warp.material_code, weft.material_code], NULL) AS material_codes,
       ARRAY(SELECT beam.beam_code FROM public.xinlan_beam beam
             WHERE beam.tenant_id=t.tenant_id AND
               (beam.id=t.beam_id OR beam.id IN
                (SELECT value::bigint FROM jsonb_array_elements_text(COALESCE(t.beam_ids,'[]'::jsonb)))))
         AS beam_codes
FROM public.xinlan_production_batch b
JOIN public.xinlan_schedule_task t ON t.tenant_id=b.tenant_id AND
 (t.batch_id=b.id OR EXISTS (SELECT 1 FROM public.xinlan_schedule_task_batch tb
                           WHERE tb.tenant_id=b.tenant_id AND tb.task_id=t.id AND tb.batch_id=b.id))
JOIN public.xinlan_schedule_plan p ON p.tenant_id=t.tenant_id AND p.id=t.plan_id
LEFT JOIN public.xinlan_machine m ON m.tenant_id=t.tenant_id AND m.id=t.machine_id
LEFT JOIN public.xinlan_process_operation po ON po.tenant_id=t.tenant_id AND po.id=t.process_operation_id
LEFT JOIN public.xinlan_operation op ON op.tenant_id=po.tenant_id AND op.id=po.operation_id
LEFT JOIN public.xinlan_production_order o ON o.tenant_id=b.tenant_id AND o.id=b.production_order_id
LEFT JOIN public.xinlan_sales_order_line sol ON sol.tenant_id=o.tenant_id AND sol.id=o.sales_order_line_id
LEFT JOIN LATERAL (
 SELECT sp.warp_material_id, sp.weft_material_id
 FROM public.xinlan_product_scheduling_parameter sp
 WHERE sp.tenant_id=b.tenant_id AND sp.product_id=sol.product_id AND sp.route_id=b.route_id
   AND sp.status='ACTIVE' AND (sp.effective_from IS NULL OR sp.effective_from<=t.start_at::date)
   AND (sp.effective_to IS NULL OR sp.effective_to>=t.start_at::date)
 ORDER BY sp.effective_from DESC NULLS LAST, sp.id DESC LIMIT 1
) param ON TRUE
LEFT JOIN public.xinlan_material warp ON warp.tenant_id=b.tenant_id AND warp.id=param.warp_material_id
LEFT JOIN public.xinlan_material weft ON weft.tenant_id=b.tenant_id AND weft.id=param.weft_material_id
WHERE b.tenant_id=:tenant_id AND b.batch_no=ANY(:batch_nos)
 AND t.status NOT IN ('CANCELLED','CANCELED')
ORDER BY b.batch_no, t.id
"""


def normalize_spec(value):
    return str(value or '').strip().replace('/', '·').replace(' ', '')


def validate_batch(batch_no, tasks, reservations):
    issues, held = [], []
    def block(detail):
        issues.append({'level': 'bad', 'title': f'{batch_no}资源锁定校验未通过', 'detail': detail})
    if not tasks:
        block('没有对应的有效排产任务，请刷新排产数据。')
    for task in tasks:
        task_id = task['task_id']
        if (task['plan_status'] != 'CONFIRMED' or task['lock_state'] != 'LOCKED'
                or task['task_status'] != 'SCHEDULED'):
            block(f'任务 {task_id} 不是已正式排产且锁定的待执行任务。')
        start, end = task['start_at'], task['end_at']
        if not start or not end or end <= start:
            block(f'任务 {task_id} 的排产时窗无效。')
            continue
        own = [r for r in reservations if r['task_id'] == task_id and r['status'] == 'HELD'
               and r['reserved_from'] <= start and r['reserved_to'] >= end
               and Decimal(str(r['reserved_qty'] or 0)) > 0]
        held.extend(own)
        if not any(r['resource_type'] == 'MACHINE' and r['resource_code'] == task['machine_code'] for r in own):
            block(f'任务 {task_id} 缺少覆盖当前时窗的机台预占。')
        weaving = '织造' in str(task.get('operation_name') or '') or int(task.get('beam_demand_qty') or 0) > 0
        if weaving:
            beams = {r['resource_code'] for r in own if r['resource_type'] == 'BEAM'}
            need = int(task.get('beam_demand_qty') or 0)
            if need <= 0 or len(beams) < need or not set(task.get('beam_codes') or []).issubset(beams):
                block(f'任务 {task_id} 缺少覆盖当前时窗的具体织轴预占，需求 {need} 根。')
            spec = normalize_spec(task.get('reed_specification'))
            qty = sum((Decimal(str(r['reserved_qty'])) for r in own if r['resource_type'] == 'COMB'
                       and normalize_spec(r.get('resource_specification') or r['resource_code']) == spec), Decimal(0))
            if not spec or qty < max(Decimal(1), Decimal(str(task.get('reed_required_qty') or 1))):
                block(f'任务 {task_id} 钢筘 {spec or "规格未知"} 的有效预占数量不足。')
            materials = {r['resource_code'] for r in own if r['resource_type'] == 'MATERIAL'}
            expected = set(task.get('material_codes') or [])
            if not materials or not expected or not expected.issubset(materials):
                block(f'任务 {task_id} 缺少覆盖当前时窗的经纬纱线预占或纱线参数。')
    if tasks and not any(r['resource_type'] == 'MATERIAL' for r in held):
        block('当前批次没有有效的纱线预占。')
    # This contains database row identifiers, not a fabricated lock/MES receipt number.
    receipt = {'source': 'database', 'batchNo': batch_no,
               'taskIds': [t['task_id'] for t in tasks],
               'tasks': [{'id': t['task_id'], 'plan_id': t['plan_id'],
                          'machine_code': t['machine_code'], 'start_at': t['start_at'],
                          'end_at': t['end_at']} for t in tasks],
               'reservations': list({r['id']: dict(r) for r in held}.values())}
    return {'batch_no': batch_no, 'ready': not issues, 'issues': issues,
            'receipt': receipt if not issues else None}


async def database_dispatch_receipts(session, tenant_id, batch_nos):
    from .quantity_validation import validate_plan_quantities
    batch_nos = list(dict.fromkeys(batch_nos))
    tasks = (await session.execute(text(TASK_SQL), {'tenant_id': tenant_id, 'batch_nos': batch_nos})).mappings().all()
    ids = list({t['task_id'] for t in tasks})
    reservations = (await session.execute(text("""
        SELECT id, task_id, resource_type, resource_code, resource_specification,
               reserved_qty, reserved_from, reserved_to, status
        FROM public.xinlan_resource_reservation
        WHERE tenant_id=:tenant_id AND task_id=ANY(:task_ids)
    """), {'tenant_id': tenant_id, 'task_ids': ids})).mappings().all() if ids else []
    batches = [validate_batch(no, [t for t in tasks if t['batch_no'] == no], reservations) for no in batch_nos]
    for plan_id in {t['plan_id'] for t in tasks}:
        issues = await validate_plan_quantities(session, tenant_id, plan_id)
        if issues:
            for batch in batches:
                if any(t['batch_no'] == batch['batch_no'] and t['plan_id'] == plan_id for t in tasks):
                    batch['ready'], batch['receipt'] = False, None
                    batch['issues'].append({'level': 'bad', 'title': '工序数量守恒校验未通过',
                        'detail': '；'.join(i.get('detail') or i['code'] for i in issues[:5])})
    return {'ready': bool(batches) and all(b['ready'] for b in batches), 'batches': batches,
            'checked_at': datetime.now(timezone.utc).isoformat(), 'mes_connected': False}
