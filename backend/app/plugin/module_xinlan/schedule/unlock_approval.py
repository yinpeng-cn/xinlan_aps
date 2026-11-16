"""Persist unlock requests; release resources only in the approval transaction."""
import json
from uuid import uuid4
from sqlalchemy import text
from app.core.exceptions import CustomException
from .schema import ScheduleUnlockBatchSchema


async def validate_chain_scope(session, tenant, ids):
    """Include every active member of the selected chains, including shared dye tasks."""
    rows = (await session.execute(text('''
        WITH RECURSIVE members AS (
            SELECT t.plan_id,t.id AS task_id,t.batch_id
            FROM public.xinlan_schedule_task t
            WHERE t.tenant_id=:t AND t.status NOT IN ('CANCELLED','CANCELED')
              AND t.plan_id IN (SELECT plan_id FROM public.xinlan_schedule_task
                               WHERE tenant_id=:t AND id=ANY(:ids))
            UNION
            SELECT t.plan_id,t.id,tb.batch_id FROM public.xinlan_schedule_task t
            JOIN public.xinlan_schedule_task_batch tb ON tb.tenant_id=t.tenant_id AND tb.task_id=t.id
            WHERE t.tenant_id=:t AND t.status NOT IN ('CANCELLED','CANCELED')
              AND t.plan_id IN (SELECT plan_id FROM public.xinlan_schedule_task
                               WHERE tenant_id=:t AND id=ANY(:ids))
        ), linked(task_id) AS (
            SELECT id FROM public.xinlan_schedule_task WHERE tenant_id=:t AND id=ANY(:ids)
            UNION
            SELECT other.task_id FROM linked l JOIN members m ON m.task_id=l.task_id
            JOIN members other ON other.plan_id=m.plan_id AND other.batch_id=m.batch_id
        ) SELECT t.id,t.lock_state,t.status FROM linked l
          JOIN public.xinlan_schedule_task t ON t.id=l.task_id AND t.tenant_id=:t
    '''), dict(t=tenant, ids=ids))).mappings().all()
    if any(r['status'] in ('RUNNING','IN_PROGRESS','COMPLETED','DONE','FINISHED') for r in rows):
        raise CustomException(msg='链路存在执行中或已完成任务，不能解锁重排',status_code=400)
    if any(r['lock_state']=='LOCKED' and r['id'] not in ids for r in rows):
        raise CustomException(msg='申请未包含整条链路或共享任务的全部锁定工序，请刷新后重新申请',status_code=400)


async def history(session, tenant):
    rows=(await session.execute(text('''SELECT * FROM public.xinlan_schedule_unlock_request
        WHERE tenant_id=:t ORDER BY created_at DESC,request_no LIMIT 200'''),dict(t=tenant))).mappings().all()
    return [dict(r['payload'],requestNo=r['request_no'],status=r['status'],
        requestedAt=r['created_at'],approvedAt=r['decided_at'] if r['status']=='APPROVED' else None,
        rejectedAt=r['decided_at'] if r['status']=='REJECTED' else None,
        requestedBy=str(r['created_by'] or ''),approvedBy=str(r['decided_by'] or '')) for r in rows]


async def submit(session,tenant,data,user):
    await session.execute(text('SELECT pg_advisory_xact_lock(hashtext(:k))'),dict(k=f'formal-schedule:{tenant}'))
    ids=sorted(set(data.task_ids))
    if not ids or any(i <= 0 for i in ids):
        raise CustomException(msg='至少选择一个有效排产任务',status_code=400)
    if len(data.reason.strip())<5:
        raise CustomException(msg='请填写至少5个字的解锁原因',status_code=400)
    tasks=(await session.execute(text('''SELECT t.id,t.version,t.lock_state,t.status,b.batch_no
        FROM public.xinlan_schedule_task t JOIN public.xinlan_production_batch b
        ON b.tenant_id=t.tenant_id AND b.id=t.batch_id
        WHERE t.tenant_id=:t AND t.id=ANY(:ids) FOR UPDATE OF t'''),dict(t=tenant,ids=ids))).mappings().all()
    if len(tasks)!=len(ids) or any(r['lock_state']!='LOCKED' or r['status'] in ('RUNNING','IN_PROGRESS','COMPLETED','DONE') for r in tasks):
        raise CustomException(msg='任务不存在、已解锁或已执行，请刷新后重新申请',status_code=400)
    await validate_chain_scope(session,tenant,ids)
    pending=(await session.execute(text("SELECT payload FROM public.xinlan_schedule_unlock_request WHERE tenant_id=:t AND status='PENDING'"),dict(t=tenant))).scalars().all()
    if any(set(p['backendTaskIds']) & set(ids) for p in pending):
        raise CustomException(msg='所选任务已有待审批解锁申请，请在消息中处理',status_code=400)
    payload=dict(backendTaskIds=ids,taskIds=[],chainIds=[],chainNos=sorted({r['batch_no'] for r in tasks}),
                 reason=data.reason.strip(),note='',versionNo='服务器正式计划',
                 taskVersions={str(r['id']):r['version'] for r in tasks})
    no='ULK-'+str(uuid4())
    await session.execute(text('''INSERT INTO public.xinlan_schedule_unlock_request
        (tenant_id,request_no,payload,created_by) VALUES (:t,:no,CAST(:p AS jsonb),:u)'''),
        dict(t=tenant,no=no,p=json.dumps(payload,ensure_ascii=False),u=user))
    return next(r for r in await history(session,tenant) if r['requestNo']==no)


async def decide(session,tenant,no,approve,user,roles):
    from .service import ScheduleService
    from app.utils.system_param_util import get_json_param
    rules=await get_json_param('xinlan_operational_rules',session,tenant_id=tenant)
    required=str(rules.get('lock',{}).get('unlock_role') or '计划主管')
    if required not in roles and '系统管理员' not in roles:
        raise CustomException(msg=f'审批解锁需要角色：{required}',status_code=403)
    await session.execute(text('SELECT pg_advisory_xact_lock(hashtext(:k))'),dict(k=f'formal-schedule:{tenant}'))
    row=(await session.execute(text('''SELECT * FROM public.xinlan_schedule_unlock_request
        WHERE tenant_id=:t AND request_no=:no FOR UPDATE'''),dict(t=tenant,no=no))).mappings().first()
    if not row or row['status']!='PENDING':
        raise CustomException(msg='解锁申请不存在或已处理',status_code=400)
    result={}
    if approve:
        p=row['payload'];ids=p['backendTaskIds']
        await validate_chain_scope(session,tenant,ids)
        versions=(await session.execute(text('SELECT id,version FROM public.xinlan_schedule_task WHERE tenant_id=:t AND id=ANY(:ids)'),dict(t=tenant,ids=ids))).all()
        if len(versions)!=len(ids) or any(p['taskVersions'].get(str(i))!=v for i,v in versions):
            raise CustomException(msg='申请后的任务版本已变化，请驳回后重新申请',status_code=400)
        result=await ScheduleService.unlock_tasks(session,tenant,ScheduleUnlockBatchSchema(task_ids=ids,reason=p['reason']),user,roles)
    await session.execute(text('''UPDATE public.xinlan_schedule_unlock_request
        SET status=:s,decided_by=:u,decided_at=now() WHERE tenant_id=:t AND request_no=:no'''),
        dict(t=tenant,no=no,s='APPROVED' if approve else 'REJECTED',u=user))
    return dict(result,request=next(r for r in await history(session,tenant) if r['requestNo']==no))
