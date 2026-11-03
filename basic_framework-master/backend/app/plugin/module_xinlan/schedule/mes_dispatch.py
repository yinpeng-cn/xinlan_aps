"""Durable CSV transport outbox and externally supplied MES receipts."""
import csv
import hashlib
import io
import json
from datetime import datetime
from uuid import uuid5
from sqlalchemy import text
from app.core.exceptions import CustomException
from .mes_export import COLUMNS, NAMESPACE


def csv_content(items):
    stream=io.StringIO(newline='')
    writer=csv.DictWriter(stream,fieldnames=COLUMNS,lineterminator='\r\n')
    writer.writeheader();writer.writerows(i['row'] for i in items)
    return '\ufeff'+stream.getvalue()


def public_record(row):
    items=row['payload']
    return dict(id=row['dispatch_no'],versionNo=f"计划{row['plan_id']}/R{row['revision']}",
        batchNo=row['batch_no'],status=row['status'],taskCount=len(items),
        successCount=sum(i['status'] in ('RECEIVED','RUNNING','COMPLETED') for i in items),
        failedCount=sum(i['status']=='FAILED' for i in items),sentAt=row['created_at'],
        attempt=row['attempt'],target='MES（CSV传输）',idempotencyKey=row['dispatch_no'],
        taskResults=[dict(taskId=i['row']['IDKEY'],status=i['status'],message=i.get('message',''),
                          mesTaskId=i.get('mes_task_id',''),actualAt=i.get('actual_at'),
                          receiptNo=i.get('receipt_no','')) for i in items])


async def history(session,tenant_id):
    rows=(await session.execute(text('''SELECT * FROM public.xinlan_mes_csv_dispatch
        WHERE tenant_id=:t ORDER BY created_at DESC,dispatch_no LIMIT 200'''),{'t':tenant_id})).mappings().all()
    return [public_record(r) for r in rows]


async def register_exports(session,tenant_id,groups,revisions,exported,warnings,operator_id):
    records=[]
    for no,tasks in groups.items():
        revision=revisions[no][0]
        dispatch_no='DSP-'+str(uuid5(NAMESPACE,f'{tenant_id}|{no}|{revision}'))
        old=(await session.execute(text('''SELECT * FROM public.xinlan_mes_csv_dispatch
            WHERE tenant_id=:t AND dispatch_no=:d FOR UPDATE'''),{'t':tenant_id,'d':dispatch_no})).mappings().first()
        if old:
            if old['status'] not in ('EXPORTED','WAITING_RECEIPT'):
                raise CustomException(msg=f'{no}已存在接收/失败/执行回执，请查看记录；仅失败项可重试')
            records.append(public_record(old));continue
        accepted=(await session.execute(text('''SELECT dispatch_no FROM public.xinlan_mes_csv_dispatch
            WHERE tenant_id=:t AND batch_no=:b AND status<>'INVALIDATED' LIMIT 1'''),{'t':tenant_id,'b':no})).first()
        if accepted:raise CustomException(msg=f'{no}已有有效下发版本，禁止创建重复派工；变更需先按解锁流程失效旧版')
        items=[]
        for row in [r for r in exported if r['批次号']==no]:
            # The entire batch window is exported: upstream preparation changes
            # must invalidate the packet as well as dye/weaving changes.
            items.append(dict(row=row,status='EXPORTED',task_ids=[t['task_id'] for t in tasks],
                task_versions={str(t['task_id']):t['task_version'] for t in tasks}))
        params=dict(t=tenant_id,d=dispatch_no,b=no,r=revision,p=tasks[0]['plan_id'],
            payload=json.dumps(items,ensure_ascii=False,default=str),w=json.dumps(warnings,ensure_ascii=False),u=operator_id)
        saved=(await session.execute(text('''INSERT INTO public.xinlan_mes_csv_dispatch
            (tenant_id,dispatch_no,batch_no,revision,plan_id,status,payload,warnings,created_by)
            VALUES (:t,:d,:b,:r,:p,'EXPORTED',CAST(:payload AS jsonb),CAST(:w AS jsonb),:u) RETURNING *'''),params)).mappings().one()
        await session.execute(text('''INSERT INTO public.xinlan_mes_csv_dispatch_attempt
            (tenant_id,dispatch_no,attempt,row_ids,exported_by) VALUES (:t,:d,1,CAST(:ids AS jsonb),:u)'''),
            dict(t=tenant_id,d=dispatch_no,ids=json.dumps([i['row']['IDKEY'] for i in items]),u=operator_id))
        records.append(public_record(saved))
    return records


async def receive(session,tenant_id,data,operator_id):
    # Reserved inbound interface: preparation only, never dye/weaving execution.
    await session.execute(text('SELECT pg_advisory_xact_lock(hashtext(:k))'),{'k':f'formal-schedule:{tenant_id}'})
    raw=data.model_dump(mode='json');digest=hashlib.sha256(json.dumps(raw,sort_keys=True).encode()).hexdigest()
    prior=(await session.execute(text("SELECT digest FROM public.xinlan_mes_preparation_event WHERE tenant_id=:t AND receipt_no=:r"),{'t':tenant_id,'r':data.receipt_no})).scalar()
    if prior:
        if prior!=digest:raise CustomException(msg='同一回执号内容不一致，拒绝覆盖')
        return {'duplicate':True,'dispatch_no':data.dispatch_no}
    row=(await session.execute(text("SELECT * FROM public.xinlan_mes_csv_dispatch WHERE tenant_id=:t AND dispatch_no=:d FOR UPDATE"),{'t':tenant_id,'d':data.dispatch_no})).mappings().first()
    if not row or row['status']=='INVALIDATED':raise CustomException(msg='下发版本不存在或已失效，回执需人工核对')
    await assert_snapshot_current(session, tenant_id, row)
    previous=(await session.execute(text("SELECT payload FROM public.xinlan_mes_preparation_event WHERE tenant_id=:t AND dispatch_no=:d AND payload->>'stage'=:s ORDER BY (payload->>'actual_at')::timestamptz DESC LIMIT 1"),dict(t=tenant_id,d=data.dispatch_no,s=data.stage))).scalar()
    if previous:
        before=datetime.fromisoformat(previous['actual_at'])
        if data.actual_at<=before:raise CustomException(msg='回执实际时间必须晚于已保存的阶段状态')
        if previous['status']=='COMPLETED' and data.status!='COMPLETED':raise CustomException(msg='阶段已完成，不允许旧状态覆盖；更正需人工核对')
    await session.execute(text("INSERT INTO public.xinlan_mes_preparation_event (tenant_id,receipt_no,dispatch_no,digest,payload,imported_by) VALUES (:t,:r,:d,:h,CAST(:p AS jsonb),:u)"),dict(t=tenant_id,r=data.receipt_no,d=data.dispatch_no,h=digest,p=json.dumps(raw),u=operator_id))
    # No production reports, material movements, task execution or resource releases.
    return {'duplicate':False,'dispatch_no':data.dispatch_no,'stage':data.stage,'status':data.status}


async def preparation_status(session,tenant_id,batch_nos):
    result={no:{stage:{'status':'COMPLETED','source':'DEFAULT_NO_RECEIPT','defaulted':True,
                      'actual_at':None,'message':'无回执默认完成'} for stage in ('YARN','WARP')} for no in batch_nos}
    rows=(await session.execute(text("""SELECT DISTINCT ON (d.batch_no,e.payload->>'stage') d.batch_no,e.payload,e.receipt_no
        FROM public.xinlan_mes_preparation_event e JOIN public.xinlan_mes_csv_dispatch d
        ON d.tenant_id=e.tenant_id AND d.dispatch_no=e.dispatch_no
        WHERE e.tenant_id=:t AND d.batch_no=ANY(:b) AND d.status<>'INVALIDATED'
        ORDER BY d.batch_no,e.payload->>'stage',(e.payload->>'actual_at')::timestamptz DESC"""),dict(t=tenant_id,b=batch_nos))).mappings().all()
    for row in rows:
        feedback=dict(row['payload'],defaulted=False,receipt_no=row['receipt_no'])
        result[row['batch_no']][feedback['stage']]=feedback
    return result


async def retry(session,tenant_id,dispatch_no,operator_id):
    from .mes_export import SQL,validate_rows,fingerprint
    from .mes_preflight import assert_dispatch_ready
    await session.execute(text('SELECT pg_advisory_xact_lock(hashtext(:k))'),{'k':f'formal-schedule:{tenant_id}'})
    row=(await session.execute(text("SELECT * FROM public.xinlan_mes_csv_dispatch WHERE tenant_id=:t AND dispatch_no=:d FOR UPDATE"),{'t':tenant_id,'d':dispatch_no})).mappings().first()
    if not row or row['status'] not in ('EXPORTED','FAILED','PARTIAL'):raise CustomException(msg='该下发版本不可重新导出')
    rows=[dict(r,tenant_id=str(tenant_id)) for r in (await session.execute(text(SQL),{'tenant_id':tenant_id,'batch_nos':[row['batch_no']]})).mappings().all()]
    try:
        groups=validate_rows(rows,[row['batch_no']])
    except ValueError as exc:
        raise CustomException(msg=str(exc)) from exc
    await assert_dispatch_ready(session,tenant_id,groups)
    digest=await session.scalar(text('''SELECT fingerprint FROM public.xinlan_mes_csv_export
        WHERE tenant_id=:t AND batch_no=:b AND revision=:r'''),
        dict(t=tenant_id,b=row['batch_no'],r=row['revision']))
    if digest != fingerprint(groups[row['batch_no']]):
        raise CustomException(msg='订单明细或计划内容已变更，请解锁并重新确认后生成新版派工')
    versions={str(t['task_id']):t['task_version'] for t in rows}
    selected=[i for i in row['payload'] if row['status']=='EXPORTED' or i['status']=='FAILED']
    if not selected:raise CustomException(msg='没有失败任务可重试')
    for item in selected:
        if any(versions.get(tid)!=v for tid,v in item['task_versions'].items()):raise CustomException(msg='任务版本已变更，不能重试旧派工')
    attempt=row['attempt']+1
    await session.execute(text("UPDATE public.xinlan_mes_csv_dispatch SET attempt=:a,updated_at=now() WHERE tenant_id=:t AND dispatch_no=:d"),dict(a=attempt,t=tenant_id,d=dispatch_no))
    await session.execute(text("INSERT INTO public.xinlan_mes_csv_dispatch_attempt (tenant_id,dispatch_no,attempt,row_ids,exported_by) VALUES (:t,:d,:a,CAST(:ids AS jsonb),:u)"),dict(t=tenant_id,d=dispatch_no,a=attempt,ids=json.dumps([i['row']['IDKEY'] for i in selected]),u=operator_id))
    return dict(csv=csv_content(selected),filename=f'{dispatch_no}_export_{attempt}.csv',row_count=len(selected),export_only=True,warnings=[])


async def assert_snapshot_current(session, tenant_id, row):
    expected={int(tid):v for item in row['payload'] for tid,v in item['task_versions'].items()}
    current=(await session.execute(text('''SELECT id,version,lock_state FROM public.xinlan_schedule_task
        WHERE tenant_id=:t AND id=ANY(:ids)'''),dict(t=tenant_id,ids=list(expected)))).mappings().all()
    if len(current)!=len(expected) or any(t['version']!=expected[t['id']] or t['lock_state']!='LOCKED' for t in current):
        raise CustomException(msg='任务版本或锁定状态已变更，旧下发包回执需人工核对')


async def invalidate_tasks(session,tenant_id,task_ids,reason):
    active=await session.scalar(text("SELECT count(*) FROM public.xinlan_mes_csv_dispatch d WHERE tenant_id=:t AND status<>'INVALIDATED' AND EXISTS (SELECT 1 FROM jsonb_array_elements(d.payload) i,jsonb_array_elements_text(i->'task_ids') tid WHERE tid::bigint=ANY(:ids))"),dict(t=tenant_id,ids=task_ids))
    if not active:return
    if not reason.strip():raise CustomException(msg='MES已生成派工包，解锁必须填写原因')
    await session.execute(text('''UPDATE public.xinlan_mes_csv_dispatch d SET status='INVALIDATED',
        updated_at=now() WHERE tenant_id=:t AND status<>'INVALIDATED' AND EXISTS
        (SELECT 1 FROM jsonb_array_elements(d.payload) i,jsonb_array_elements_text(i->'task_ids') tid
         WHERE tid::bigint=ANY(:ids))'''),dict(t=tenant_id,ids=task_ids))


async def assert_not_dispatched(session,tenant_id,task_ids):
    active=await session.scalar(text("SELECT count(*) FROM public.xinlan_mes_csv_dispatch d WHERE tenant_id=:t AND status<>'INVALIDATED' AND EXISTS (SELECT 1 FROM jsonb_array_elements(d.payload) i,jsonb_array_elements_text(i->'task_ids') tid WHERE tid::bigint=ANY(:ids))"),dict(t=tenant_id,ids=task_ids))
    if active:raise CustomException(msg='任务已有MES派工CSV，必须先填写原因解锁，使旧派工版本失效后再调整')
