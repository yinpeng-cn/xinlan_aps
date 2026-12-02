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
    writer=csv.DictWriter(stream,fieldnames=COLUMNS,lineterminator='\r\n',extrasaction='ignore')
    # 与正常导出同一口径：GONGDANDTLID 只在本系统内部标批次，不写进给工厂的文件。
    writer.writeheader();writer.writerows({**i['row'],'GONGDANDTLID':''} for i in items)
    return '\ufeff'+stream.getvalue()


def public_record(row, include_details=True):
    items=row.get('payload') or []
    task_count=int(row.get('task_count') if row.get('task_count') is not None else len(items))
    success_count=int(row.get('success_count') if row.get('success_count') is not None else sum(i['status'] in ('RECEIVED','RUNNING','COMPLETED') for i in items))
    failed_count=int(row.get('failed_count') if row.get('failed_count') is not None else sum(i['status']=='FAILED' for i in items))
    return dict(id=row['dispatch_no'],versionNo=f"计划{row['plan_id']}/R{row['revision']}",
        batchNo=row['batch_no'],revision=row['revision'],status=row['status'],taskCount=task_count,
        successCount=success_count, failedCount=failed_count,sentAt=row['created_at'],
        attempt=row['attempt'],target='MES（CSV传输）',idempotencyKey=row['dispatch_no'],
        taskResults=[dict(taskId=i['row']['IDKEY'],status=i['status'],message=i.get('message',''),
                          mesTaskId=i.get('mes_task_id',''),actualAt=i.get('actual_at'),
                          receiptNo=i.get('receipt_no','')) for i in items] if include_details else [])


async def history(session, tenant_id, page=1, page_size=20):
    # 导出派工已不再建立记录；历史里的 EXPORTED 行只是旧版导出的流水，不代表已下发MES，
    # 发送超时（写入结果未知）的记录会落成 SENDING，仍在这里可见。
    page=max(1, int(page or 1))
    page_size=min(50, max(1, int(page_size or 20)))
    total=await session.scalar(text('''SELECT count(*) FROM public.xinlan_mes_csv_dispatch
        WHERE tenant_id=:t AND status<>'EXPORTED' '''), {'t':tenant_id})
    rows=(await session.execute(text('''SELECT d.dispatch_no,d.plan_id,d.batch_no,d.revision,d.status,
        d.created_at,d.attempt,
        COALESCE(jsonb_array_length(d.payload),0) AS task_count,
        COALESCE(stats.success_count,0) AS success_count,
        COALESCE(stats.failed_count,0) AS failed_count
        FROM public.xinlan_mes_csv_dispatch d
        LEFT JOIN LATERAL (
            SELECT count(*) FILTER (WHERE item->>'status' IN ('RECEIVED','RUNNING','COMPLETED')) AS success_count,
                   count(*) FILTER (WHERE item->>'status' = 'FAILED') AS failed_count
            FROM jsonb_array_elements(COALESCE(d.payload,'[]'::jsonb)) item
        ) stats ON TRUE
        WHERE d.tenant_id=:t AND d.status<>'EXPORTED'
        ORDER BY d.created_at DESC,d.dispatch_no
        LIMIT :limit OFFSET :offset'''),
        {'t':tenant_id,'limit':page_size,'offset':(page-1)*page_size})).mappings().all()
    return {'items':[public_record(r, include_details=False) for r in rows],
            'total':int(total or 0),'page':page,'page_size':page_size,
            'has_more':page*page_size < int(total or 0)}


async def detail(session, tenant_id, dispatch_no):
    row=(await session.execute(text('''SELECT * FROM public.xinlan_mes_csv_dispatch
        WHERE tenant_id=:t AND dispatch_no=:d'''), {'t':tenant_id,'d':dispatch_no})).mappings().first()
    return public_record(row, include_details=True) if row else None


async def register_exports(session,tenant_id,groups,revisions,exported,warnings,operator_id,allow_resend=False):
    records=[]
    for no,tasks in groups.items():
        revision=revisions[no][0]
        dispatch_no='DSP-'+str(uuid5(NAMESPACE,f'{tenant_id}|{no}|{revision}'))
        old=(await session.execute(text('''SELECT * FROM public.xinlan_mes_csv_dispatch
            WHERE tenant_id=:t AND dispatch_no=:d FOR UPDATE'''),{'t':tenant_id,'d':dispatch_no})).mappings().first()
        if old:
            # SENT 只是「已推送ERP」，SENDING 是发送超时后写入结果未知的挂起态：
            # 都允许再次查看/导出同一份派工。真实接收或执行回执才挡住覆盖。
            allowed={'EXPORTED','WAITING_RECEIPT','SENDING','SENT'}
            if allow_resend:
                allowed.add('FAILED')
            if old['status'] not in allowed:
                raise CustomException(msg=f'{no}已存在接收/失败/执行回执，请查看记录；仅失败项可重试')
            records.append(public_record(old));continue
        # 导出只出派工表，不写 Oracle、不产生回执，所以不因「已有有效下发版本」阻断；
        # 指纹变化（含 CSV 口径升级）只生成新版本号，旧版留在记录里等人工核对。
        active=(await session.execute(text('''SELECT dispatch_no FROM public.xinlan_mes_csv_dispatch
            WHERE tenant_id=:t AND batch_no=:b AND status NOT IN ('INVALIDATED','EXPORTED') AND dispatch_no<>:d
            ORDER BY revision DESC LIMIT 1'''),{'t':tenant_id,'b':no,'d':dispatch_no})).first()
        if active:
            warnings.append(f'{no}已存在有效下发版本 {active[0]}，本次已按新版本号导出派工表；旧版回执仍需人工核对')
        items=[]
        for row in [r for r in exported if r['GONGDANDTLID']==no]:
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


async def _yarn_pick_status(session,tenant_id,batch_nos):
    """按 WMS 领料出库明细判定领纱是否完成。

    领料行由 ETL 3b 落成 ``PICK-<领料订单>-<纱种>`` 的车间批次，只带订单和纱种两级，
    没有生产批次号和产品编码，所以按「批次所属订单主单号 + 该批次需要的纱种」匹配：
    每种纱都出现对应出库行才算完成，只匹配到一部分按领纱中。
    """
    rows=(await session.execute(text("""
        WITH batches AS (
            SELECT b.batch_no, po.production_order_no,
                   b.selected_yarns::jsonb AS selected_yarns,
                   COALESCE(card.warp_yarns::jsonb, '[]'::jsonb)
                     || COALESCE(card.weft_yarns::jsonb, '[]'::jsonb) AS card_yarns
            FROM public.xinlan_production_batch b
            JOIN public.xinlan_production_order po
              ON po.tenant_id = b.tenant_id AND po.id = b.production_order_id
            LEFT JOIN public.xinlan_sales_order_line sol
              ON sol.tenant_id = po.tenant_id AND sol.id = po.sales_order_line_id
            LEFT JOIN public.xinlan_sales_order so
              ON so.tenant_id = sol.tenant_id AND so.id = sol.sales_order_id
            LEFT JOIN public.xinlan_product p
              ON p.tenant_id = sol.tenant_id AND p.id = sol.product_id
            LEFT JOIN LATERAL (
                SELECT oo.production_quantity, oo.order_product_no, oo.production_product_no,
                       oo.warp_yarns, oo.weft_yarns
                FROM public.xinlan_original_order oo
                WHERE oo.tenant_id = po.tenant_id
                  AND oo.order_no = so.sales_order_no
                  AND oo.source_detail_key = sol.source_detail_key
                  AND upper(trim(COALESCE(oo.production_product_no, oo.order_product_no)))
                      = upper(trim(p.product_code))
                ORDER BY (oo.seq_no = sol.line_no) DESC NULLS LAST, oo.seq_no NULLS LAST, oo.id
                LIMIT 1
            ) card ON TRUE
            WHERE b.tenant_id = :t AND b.batch_no = ANY(:b)
        ), yarn_rows AS (
            SELECT b.batch_no, b.production_order_no, item AS yarn
            FROM batches b
            CROSS JOIN LATERAL jsonb_array_elements(
                CASE WHEN jsonb_typeof(b.selected_yarns) = 'array'
                          AND jsonb_array_length(b.selected_yarns) > 0
                     THEN b.selected_yarns ELSE b.card_yarns END) item
        ), required AS (
            SELECT DISTINCT batch_no, production_order_no, material_id, yarn_code FROM (
                SELECT y.batch_no, y.production_order_no,
                       COALESCE(NULLIF(y.yarn->>'material_id', '')::bigint, m.id) AS material_id,
                       lower(trim(COALESCE(
                           y.yarn->>'material_code', y.yarn->>'yarn_material_code',
                           y.yarn->>'yarn_code'))) AS yarn_code
                FROM yarn_rows y
                LEFT JOIN public.xinlan_material m
                  ON m.tenant_id = :t
                 AND lower(trim(m.material_code)) = lower(trim(COALESCE(
                       y.yarn->>'material_code', y.yarn->>'yarn_material_code', y.yarn->>'yarn_code')))
            ) x
        ), picks AS (
            SELECT i.id, i.material_id, i.snapshot_at,
                   upper(trim(COALESCE(m.material_code, ''))) AS material_code,
                   upper(trim(i.lot_no)) AS lot_no,
                   upper(trim(COALESCE(i.source_order_no, ''))) AS source_order_no
            FROM public.xinlan_inventory_lot i
            JOIN public.xinlan_material m ON m.tenant_id = i.tenant_id AND m.id = i.material_id
            WHERE i.tenant_id = :t
              AND upper(trim(COALESCE(i.source_system, ''))) = 'WMS-PICKED'
              AND COALESCE(i.status, 'AVAILABLE') IN ('AVAILABLE', 'ACTIVE', '可用', '在库')
              AND upper(trim(i.lot_no)) LIKE 'PICK-%'
              AND i.material_id IN (SELECT material_id FROM required WHERE material_id IS NOT NULL)
        )
        SELECT b.batch_no,
               count(DISTINCT r.material_id) AS required_count,
               count(DISTINCT r.material_id) FILTER (WHERE p.id IS NOT NULL) AS matched_count,
               count(DISTINCT r.yarn_code) FILTER (
                   WHERE r.material_id IS NULL AND COALESCE(r.yarn_code, '') <> '') AS unresolved_count,
               max(p.snapshot_at) AS picked_at
        FROM batches b
        LEFT JOIN required r ON r.batch_no = b.batch_no
        LEFT JOIN picks p
          ON p.material_id = r.material_id
         AND p.material_code <> ''
         AND right(p.lot_no, length(p.material_code) + 1) = '-' || p.material_code
         AND length(p.lot_no) > length(p.material_code) + 6
         AND regexp_replace(
                 CASE WHEN p.source_order_no <> '' THEN p.source_order_no
                      ELSE substr(p.lot_no, 6, length(p.lot_no) - length(p.material_code) - 6)
                 END,
                 '-[0-9]+$', '')
             = regexp_replace(upper(trim(r.production_order_no)), '-[0-9]+$', '')
        GROUP BY b.batch_no
        """),dict(t=tenant_id,b=batch_nos))).mappings().all()
    result={}
    for row in rows:
        required=int(row['required_count'] or 0);matched=int(row['matched_count'] or 0)
        unresolved=int(row['unresolved_count'] or 0)
        if unresolved:
            status,message='PENDING',f'有{unresolved}种纱未挂接物料主数据，无法核对领料出库'
        elif not required:
            status,message='PENDING','未挂接批次纱线需求，无法核对领料出库'
        elif not matched:
            status,message='PENDING',f'未查到领料出库明细（需{required}种纱）'
        elif matched<required:
            status,message='IN_PROGRESS',f'领料出库已匹配 {matched}/{required} 种纱'
        else:
            status,message='COMPLETED',f'领料出库已匹配 {matched}/{required} 种纱'
        result[row['batch_no']]={'status':status,'source':'WMS_PICK','defaulted':False,
            'actual_at':row['picked_at'].isoformat() if row['picked_at'] else None,
            'message':message,'required_yarn_count':required,'matched_yarn_count':matched,
            'unresolved_yarn_count':unresolved}
    return result


# 导出派工/生成表格只产出 CSV，不算下发；只有真正推送到 MES（SENT 及之后）才允许
# 任务卡展示执行状态。EXPORTED/FAILED 仍停留在「逻辑时间窗」。
_DISPATCHED_STATUSES=('WAITING_RECEIPT','SENT','PARTIAL','RECEIVED','RUNNING','COMPLETED')


async def preparation_status(session,tenant_id,batch_nos,*,include_undispatched_yarn=False):
    if not batch_nos:
        return {}
    # 整经维持原约定：无回执按完成展示，但同样必须等 MES 下发后才成立。
    # 领纱不再默认完成，MES 下发后必须能在纱线出库表里找到对应订单+纱种的明细，
    # 否则只能是待领纱/领纱中。
    result={no:{} for no in batch_nos}
    dispatched=set((await session.execute(text("""SELECT DISTINCT batch_no FROM public.xinlan_mes_csv_dispatch
        WHERE tenant_id=:t AND batch_no=ANY(:b) AND status=ANY(:s)"""),
        dict(t=tenant_id,b=batch_nos,s=list(_DISPATCHED_STATUSES)))).scalars().all())
    for no in dispatched:
        result[no]['WARP']={'status':'COMPLETED','source':'DEFAULT_NO_RECEIPT','defaulted':True,
                            'actual_at':None,'message':'无回执默认完成'}
    rows=(await session.execute(text("""SELECT DISTINCT ON (d.batch_no,e.payload->>'stage') d.batch_no,e.payload,e.receipt_no
        FROM public.xinlan_mes_preparation_event e JOIN public.xinlan_mes_csv_dispatch d
        ON d.tenant_id=e.tenant_id AND d.dispatch_no=e.dispatch_no
        WHERE e.tenant_id=:t AND d.batch_no=ANY(:b) AND d.status=ANY(:s)
        ORDER BY d.batch_no,e.payload->>'stage',(e.payload->>'actual_at')::timestamptz DESC"""),
        dict(t=tenant_id,b=batch_nos,s=list(_DISPATCHED_STATUSES)))).mappings().all()
    for row in rows:
        feedback=dict(row['payload'],defaulted=False,receipt_no=row['receipt_no'])
        result[row['batch_no']][feedback['stage']]=feedback
    pending=[no for no in batch_nos if (include_undispatched_yarn or no in dispatched)
             and 'YARN' not in result[no]]
    if pending:
        for no,state in (await _yarn_pick_status(session,tenant_id,pending)).items():
            result[no]['YARN']=state
    return result


async def load_yarn_picking_in_progress(session, tenant_id, batch_nos):
    """Read active picking from MES receipts and WMS outbound records."""
    if not batch_nos:
        return set()
    has_mes_receipts = await session.scalar(text("""
        SELECT to_regclass('public.xinlan_mes_csv_dispatch') IS NOT NULL
           AND to_regclass('public.xinlan_mes_preparation_event') IS NOT NULL
    """))
    if has_mes_receipts:
        states = await preparation_status(
            session, tenant_id, batch_nos, include_undispatched_yarn=True,
        )
        return {no for no, stages in states.items()
                if stages.get('YARN', {}).get('status') == 'IN_PROGRESS'}
    states = await _yarn_pick_status(session, tenant_id, batch_nos)
    return {no for no, state in states.items() if state.get('status') == 'IN_PROGRESS'}


async def retry(session,tenant_id,dispatch_no,operator_id):
    from .mes_export import SQL,validate_rows,fingerprint
    from .mes_preflight import assert_dispatch_ready
    await session.execute(text('SELECT pg_advisory_xact_lock(hashtext(:k))'),{'k':f'formal-schedule:{tenant_id}'})
    row=(await session.execute(text("SELECT * FROM public.xinlan_mes_csv_dispatch WHERE tenant_id=:t AND dispatch_no=:d FOR UPDATE"),{'t':tenant_id,'d':dispatch_no})).mappings().first()
    if not row or row['status'] not in ('EXPORTED','FAILED','PARTIAL','SENT'):raise CustomException(msg='该下发版本不可重新导出')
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
    from . import mes_numbering
    retry_warnings=[]
    try:
        # 重新导出按 ERP 现值 + 已发序号台账续号；不改派工记录本身。
        keys=list(dict.fromkeys([(i['row'].get('ORDERNO'),i['row'].get('ITEMNO')) for i in selected]))
        mes_numbering.renumber([i['row'] for i in selected],
                               mes_numbering.plan(await mes_numbering.fetch(tenant_id, keys),
                                                  await mes_numbering.ledger(session, tenant_id, keys)))
    except mes_numbering.NumberingUnavailable as exc:
        retry_warnings.append(f'{exc.msg}；本次沿用原派工里的GONXUHAOS')
    attempt=row['attempt']+1
    await session.execute(text("UPDATE public.xinlan_mes_csv_dispatch SET attempt=:a,updated_at=now() WHERE tenant_id=:t AND dispatch_no=:d"),dict(a=attempt,t=tenant_id,d=dispatch_no))
    await session.execute(text("INSERT INTO public.xinlan_mes_csv_dispatch_attempt (tenant_id,dispatch_no,attempt,row_ids,exported_by) VALUES (:t,:d,:a,CAST(:ids AS jsonb),:u)"),dict(t=tenant_id,d=dispatch_no,a=attempt,ids=json.dumps([i['row']['IDKEY'] for i in selected]),u=operator_id))
    return dict(csv=csv_content(selected),filename=f'{dispatch_no}_export_{attempt}.csv',row_count=len(selected),export_only=True,warnings=retry_warnings)


async def assert_snapshot_current(session, tenant_id, row):
    expected={int(tid):v for item in row['payload'] for tid,v in item['task_versions'].items()}
    current=(await session.execute(text('''SELECT id,version,lock_state FROM public.xinlan_schedule_task
        WHERE tenant_id=:t AND id=ANY(:ids)'''),dict(t=tenant_id,ids=list(expected)))).mappings().all()
    if len(current)!=len(expected) or any(t['version']!=expected[t['id']] or t['lock_state']!='LOCKED' for t in current):
        raise CustomException(msg='任务版本或锁定状态已变更，旧下发包回执需人工核对')


async def invalidate_tasks(session,tenant_id,task_ids,reason):
    # 只有真正下发过MES的包才需要在解锁时失效；EXPORTED 是旧版「导出即建记录」的流水，
    # 不代表已下发，不该逼用户填解锁原因。
    active=await session.scalar(text("SELECT count(*) FROM public.xinlan_mes_csv_dispatch d WHERE tenant_id=:t AND status NOT IN ('INVALIDATED','EXPORTED') AND EXISTS (SELECT 1 FROM jsonb_array_elements(d.payload) i,jsonb_array_elements_text(i->'task_ids') tid WHERE tid::bigint=ANY(:ids))"),dict(t=tenant_id,ids=task_ids))
    if not active:return
    if not reason.strip():raise CustomException(msg='MES已生成派工包，解锁必须填写原因')
    await session.execute(text('''UPDATE public.xinlan_mes_csv_dispatch d SET status='INVALIDATED',
        updated_at=now() WHERE tenant_id=:t AND status NOT IN ('INVALIDATED','EXPORTED') AND EXISTS
        (SELECT 1 FROM jsonb_array_elements(d.payload) i,jsonb_array_elements_text(i->'task_ids') tid
         WHERE tid::bigint=ANY(:ids))'''),dict(t=tenant_id,ids=task_ids))


async def assert_not_dispatched(session,tenant_id,task_ids):
    # 导出派工不建记录；历史 EXPORTED 行不构成「已下发」事实，不能挡重新排产/调整。
    active=await session.scalar(text("SELECT count(*) FROM public.xinlan_mes_csv_dispatch d WHERE tenant_id=:t AND status NOT IN ('INVALIDATED','EXPORTED') AND EXISTS (SELECT 1 FROM jsonb_array_elements(d.payload) i,jsonb_array_elements_text(i->'task_ids') tid WHERE tid::bigint=ANY(:ids))"),dict(t=tenant_id,ids=task_ids))
    if active:raise CustomException(msg='任务已有MES派工CSV，必须先填写原因解锁，使旧派工版本失效后再调整')
