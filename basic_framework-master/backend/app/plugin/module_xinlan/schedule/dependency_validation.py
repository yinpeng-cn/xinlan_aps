"""Final precedence check, including shared tasks on a member's own route."""
from collections import defaultdict
from datetime import timedelta
from sqlalchemy import text
from app.core.exceptions import CustomException
from .logical_operations import logical_windows


def dependency_issues(steps, relations):
    def step_label(step):
        name = str(step.get('step_name') or '').strip()
        code = str(step.get('step_code') or '').strip()
        return name or code or str(step.get('step_id'))

    operation_names = {
        int(step['operation_id']): step_label(step)
        for step in steps
        if step.get('operation_id') is not None
    }
    grouped = defaultdict(dict)
    for row in steps:
        key = (row['batch_id'], row['route_id'])
        step = grouped[key].setdefault(row['step_id'],dict(row))
        step['start_at'] = min(step['start_at'],row['start_at'])
        step['end_at'] = max(step['end_at'],row['end_at'])
    issues=[]
    for (bid,rid), values in grouped.items():
        ordered=sorted(values.values(),key=lambda r:(r['seq_no'],r['step_id']))
        for a,b in zip(ordered,ordered[1:]):
            if a['end_at']+timedelta(minutes=b['handover_minutes'])>b['start_at']:
                issues.append(f"批次 {bid} 工序 {step_label(a)}→{step_label(b)} 交接时窗不足")
        by_operation=defaultdict(list)
        for step in ordered:
            by_operation[step['operation_id']].append(step)
        for relation in relations:
            if relation['route_id']!=rid:
                continue
            for a in by_operation[relation['predecessor_operation_id']]:
                for b in by_operation[relation['successor_operation_id']]:
                    kind=relation['precedence_type'] or 'FS'
                    left=a['start_at'] if kind in ('SS','SF') else a['end_at']
                    right=b['end_at'] if kind in ('FF','SF') else b['start_at']
                    if left+timedelta(minutes=relation['min_lag_minutes'] or 0)>right:
                        predecessor = operation_names.get(int(relation['predecessor_operation_id']), str(relation['predecessor_operation_id']))
                        successor = operation_names.get(int(relation['successor_operation_id']), str(relation['successor_operation_id']))
                        issues.append(f"批次 {bid} 工序依赖 {predecessor}→{successor}（{kind}）不满足")
    return issues


async def assert_dependency_windows(session,tenant_id,plan_id,batch_ids):
    params=dict(tenant=tenant_id,plan=plan_id,bids=list(batch_ids))
    rows=(await session.execute(text("""
      WITH membership AS (
       SELECT t.id task_id,t.batch_id FROM public.xinlan_schedule_task t
       WHERE t.tenant_id=:tenant AND t.plan_id=:plan
       UNION SELECT tb.task_id,tb.batch_id FROM public.xinlan_schedule_task_batch tb
       JOIN public.xinlan_schedule_task t ON t.tenant_id=tb.tenant_id AND t.id=tb.task_id
       WHERE t.tenant_id=:tenant AND t.plan_id=:plan
      )
      SELECT mb.batch_id,b.route_id,op.id step_id,op.operation_id,op.seq_no,
       operation.operation_name AS step_name,operation.operation_code AS step_code,t.start_at,t.end_at,
       CASE WHEN upper(m.machine_type) LIKE '%WEAV%' OR upper(m.machine_type) LIKE '%LOOM%' OR m.machine_type LIKE '%织%'
        THEN coalesce(param.preparation_minutes,480)+coalesce(op.min_transfer_minutes,240)
        ELSE coalesce(op.min_transfer_minutes,0) END handover_minutes
      FROM membership mb JOIN public.xinlan_schedule_task t ON t.id=mb.task_id AND t.tenant_id=:tenant
      JOIN public.xinlan_production_batch b ON b.id=mb.batch_id AND b.tenant_id=t.tenant_id
      JOIN public.xinlan_process_operation own ON own.id=t.process_operation_id AND own.tenant_id=t.tenant_id
      JOIN public.xinlan_process_operation op ON op.tenant_id=t.tenant_id AND op.route_id=b.route_id
       AND (op.id=own.id OR (own.route_id<>b.route_id AND op.operation_id=own.operation_id))
      JOIN public.xinlan_operation operation ON operation.tenant_id=op.tenant_id AND operation.id=op.operation_id
      LEFT JOIN public.xinlan_machine m ON m.tenant_id=t.tenant_id AND m.id=t.machine_id
      JOIN public.xinlan_production_order po ON po.tenant_id=b.tenant_id AND po.id=b.production_order_id
      JOIN public.xinlan_sales_order_line sol ON sol.tenant_id=po.tenant_id AND sol.id=po.sales_order_line_id
      LEFT JOIN LATERAL (SELECT sp.preparation_minutes FROM public.xinlan_product_scheduling_parameter sp
       WHERE sp.tenant_id=t.tenant_id AND sp.product_id=sol.product_id AND sp.route_id=b.route_id AND sp.status='ACTIVE'
        AND (sp.effective_from IS NULL OR sp.effective_from<=t.start_at::date)
        AND (sp.effective_to IS NULL OR sp.effective_to>=t.start_at::date)
       ORDER BY sp.effective_from DESC NULLS LAST,sp.id DESC LIMIT 1) param ON TRUE
      WHERE mb.batch_id=ANY(:bids) AND t.plan_id=:plan AND t.status NOT IN ('CANCELLED','CANCELED')
    """),params)).mappings().all()
    batches=(await session.execute(text("""SELECT id,route_id,quantity,material_ready_at
     FROM public.xinlan_production_batch WHERE tenant_id=:tenant AND id=ANY(:bids)"""),params)).mappings().all()
    operations=(await session.execute(text("""SELECT po.*,o.operation_code
     FROM public.xinlan_process_operation po JOIN public.xinlan_operation o
      ON o.tenant_id=po.tenant_id AND o.id=po.operation_id
     WHERE po.tenant_id=:tenant AND po.route_id=ANY(:routes) AND po.status='ACTIVE'"""),
     dict(tenant=tenant_id,routes=list({b['route_id'] for b in batches})))).mappings().all()
    from .service import ScheduleService
    logical,logical_issues=logical_windows(batches,operations,rows,ScheduleService._operation_minutes,
        readiness_as_risk=True)
    # The preparation+transfer gap for weaving already covers these logical
    # workshop stages. Check the full sequence using each route step's transfer,
    # instead of applying the aggregate preparation again after mounting.
    full_rows=[dict(r) for r in rows]
    logical_routes={r['route_id'] for r in logical if r['operation_code'] in {'OP-109','OP-110'}}
    by_step={o['id']:o for o in operations}
    for row in full_rows:
        if row['route_id'] in logical_routes:
            row['handover_minutes']=max(0,int(by_step[row['step_id']]['min_transfer_minutes'] or 0))
    full_rows.extend(logical)
    relations=(await session.execute(text("""SELECT route_id,predecessor_operation_id,successor_operation_id,
     precedence_type,min_lag_minutes FROM public.xinlan_process_operation_precedence
     WHERE tenant_id=:tenant AND route_id=ANY(:routes)"""),
     dict(tenant=tenant_id,routes=list({r['route_id'] for r in rows})))).mappings().all()
    issues=logical_issues+dependency_issues(rows,relations)+dependency_issues(full_rows,relations)
    if issues:
        raise CustomException(msg="工序先后关系终检失败："+'；'.join(issues[:5]),status_code=400)
    return logical
