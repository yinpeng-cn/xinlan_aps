"""APS dispatch CSV. Export audit only: never updates MES/execution/lock states."""
import csv
import hashlib
import io
import json
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

from sqlalchemy import text
from app.core.exceptions import CustomException

COLUMNS = "IDKEY GONXUHAOS ORDERNO PONO ORDERID ITEMNO ITEMBIANHAO GONGYIBIANMA GUIGE ZUZHI JIAOQI JIHUALIANG STARTTIME ENDTIME SHENGCHANJINDU STATUS MEMO PLANTIME PLANNAME GONGXUNAME ZHOULEI CHEJIAN JITAI DANWEI YEWUYUAN RANSELEIXING PEIBUAMOUNT PLANSTATUS PLANSEQ GONGXUCHANLIANG GONGXUCHANLIANGFEN1 GONGXUCHANLIANGFEN2 GONGXUCHANLIANGFEN3 GONGXUCHANLIANGFEN4 GONGXUCHANLIANGFEN5 JIHUAZHUANGTAI ZHIZAOJIAGONGHU ZHENGLICHEJIAN GANGHAO CHANGDU RUKO PEIBUMENFU KOHAO KOFU DAILIIDKEY GANGCI BANBENHAO JIANGRANLENGTH GONGDANID GONGDANDTLID".split()
NAMESPACE = UUID('d229c10e-c8f0-5d7f-9dc3-2278ae68d95d')
# 工厂 X_CUSTOMORDERPLAN 的 GONXUHAOS 是订单明细内的行号，不是工艺先后：
# 织造行是排产时先建的基础行，恒为 1，染色行随后追加（MW261845=1织造/2束染/3束染）。
STAGES = {'织造': '织造工序', '片染': '片染工序', '束染': '束染工序'}
INITIAL_STAGE_STATUS = {'片染': '计划整经', '束染': '计划球经', '织造': '织造工艺'}
CHINA = ZoneInfo('Asia/Shanghai')
CSV_RULE_VERSION = 'APS-MES-CSV-20261110-09'

# Associations take precedence: a shared task's representative batch is not an extra member.
SQL = """
WITH members AS (
 SELECT t.id task_id,tb.batch_id,tb.quantity member_qty FROM public.xinlan_schedule_task t
 JOIN public.xinlan_schedule_task_batch tb ON tb.task_id=t.id AND tb.tenant_id=t.tenant_id
 WHERE t.tenant_id=:tenant_id
 UNION ALL
 SELECT t.id,t.batch_id,b.quantity FROM public.xinlan_schedule_task t
 JOIN public.xinlan_production_batch b ON b.id=t.batch_id AND b.tenant_id=t.tenant_id
 WHERE t.tenant_id=:tenant_id AND NOT EXISTS
 (SELECT 1 FROM public.xinlan_schedule_task_batch tb WHERE tb.tenant_id=t.tenant_id AND tb.task_id=t.id)
)
SELECT b.id batch_id,b.batch_no,b.quantity batch_qty,t.id task_id,t.version task_version,t.plan_id,
 p.version plan_version,p.manual_change_seq,p.status plan_status,t.status task_status,t.lock_state,
 t.start_at,t.end_at,mem.member_qty,op.operation_name,op.operation_code,
 m.machine_code,w.workshop_name,beam.beam_types selected_beam_type,
 so.sales_order_no,pd.product_code,sol.source_detail_key,to_jsonb(d) detail,h.salesname salesperson,
 pir.productcode pianran_productcode,pir.ganghao pianran_ganghao,pir.ganghao_count pianran_ganghaos,
 pir.nowplans pianran_nowplans,
 shu.productcode shuran_productcode,shu.ganghao shuran_ganghao,shu.ganghao_count shuran_ganghaos,
 shu.nowplans shuran_nowplans
FROM members mem JOIN public.xinlan_schedule_task t ON t.id=mem.task_id AND t.tenant_id=:tenant_id
JOIN public.xinlan_schedule_plan p ON p.id=t.plan_id AND p.tenant_id=t.tenant_id
JOIN public.xinlan_production_batch b ON b.id=mem.batch_id AND b.tenant_id=t.tenant_id
JOIN public.xinlan_production_order o ON o.id=b.production_order_id AND o.tenant_id=b.tenant_id
JOIN public.xinlan_sales_order_line sol ON sol.id=o.sales_order_line_id AND sol.tenant_id=o.tenant_id
JOIN public.xinlan_sales_order so ON so.id=sol.sales_order_id AND so.tenant_id=sol.tenant_id
JOIN public.xinlan_product pd ON pd.id=sol.product_id AND pd.tenant_id=sol.tenant_id
JOIN public.xinlan_process_operation pop ON pop.id=t.process_operation_id AND pop.tenant_id=t.tenant_id
JOIN public.xinlan_operation op ON op.id=pop.operation_id AND op.tenant_id=pop.tenant_id
LEFT JOIN public.xinlan_machine m ON m.id=t.machine_id AND m.tenant_id=t.tenant_id
LEFT JOIN public.xinlan_workshop w ON w.id=m.workshop_id AND w.tenant_id=m.tenant_id
LEFT JOIN LATERAL (
 SELECT string_agg(DISTINCT bm.beam_type, '、' ORDER BY bm.beam_type) beam_types
   FROM public.xinlan_beam bm
  WHERE bm.tenant_id=t.tenant_id
    AND (bm.id=t.beam_id OR bm.id IN
     (SELECT value::bigint FROM jsonb_array_elements_text(coalesce(t.beam_ids,'[]'::jsonb))))
) beam ON true
LEFT JOIN stg.aps_order_detail d ON trim(d.idkey)=sol.source_detail_key
 AND upper(trim(d.orderid))=upper(trim(so.sales_order_no)) AND upper(trim(d.itemno))=upper(trim(pd.product_code))
LEFT JOIN stg.stg_raw_x_customorder h ON upper(trim(h.orderno))=upper(trim(d.orderid))
-- MES 录入编码 ITEMBIANHAO 取对应订单产品的染色计划 PRODUCTCODE（片染/束染表）。
-- 染色计划表的 ORDERID 带拆单后缀（如 MW262000-1），明细是裸订单号，按去后缀比对。
-- GANGHAO/CHANGDU/JIHUALIANG 同源染色计划：取首缸缸号，NOWPLAN 取回首段与各段算式。
LEFT JOIN LATERAL (
 SELECT min(nullif(trim(p.productcode),'')) AS productcode,
        split_part((array_agg(trim(p.ganghao) ORDER BY p.planid)
          FILTER (WHERE nullif(trim(p.ganghao),'') IS NOT NULL))[1], '/', 1) AS ganghao,
        count(DISTINCT nullif(regexp_replace(split_part(trim(p.ganghao),'/',1),'[AB]$',''),''))
          AS ganghao_count,
        array_agg(p.nowplan::text ORDER BY p.planid) FILTER (WHERE p.nowplan IS NOT NULL) AS nowplans
   FROM stg.stg_raw_x_craft_pianranplan p
  WHERE upper(trim(p.itemno))=upper(trim(d.itemno))
    AND regexp_replace(trim(p.orderid),'-[0-9]+$','')
      = regexp_replace(trim(d.orderid),'-[0-9]+$','')
) pir ON true
LEFT JOIN LATERAL (
 SELECT min(nullif(trim(s.productcode),'')) AS productcode,
        split_part((array_agg(trim(s.ganghao) ORDER BY s.planid)
          FILTER (WHERE nullif(trim(s.ganghao),'') IS NOT NULL))[1], '/', 1) AS ganghao,
        count(DISTINCT nullif(regexp_replace(split_part(trim(s.ganghao),'/',1),'[AB]$',''),''))
          AS ganghao_count,
        array_agg(s.nowplan ORDER BY s.planid) FILTER (WHERE nullif(trim(s.nowplan),'') IS NOT NULL) AS nowplans
   FROM stg.stg_raw_x_craft_shuranplan s
  WHERE upper(trim(s.itemno))=upper(trim(d.itemno))
    AND regexp_replace(trim(s.orderid),'-[0-9]+$','')
      = regexp_replace(trim(d.orderid),'-[0-9]+$','')
) shu ON true
WHERE b.batch_no=ANY(:batch_nos) AND t.status NOT IN ('CANCELLED','CANCELED')
 AND p.status='CONFIRMED'
ORDER BY b.batch_no,t.id
FOR SHARE OF t,p,b
"""


def number(value):
    try:
        n = Decimal(str(value))
        return n if n.is_finite() else None
    except (InvalidOperation, TypeError, ValueError):
        return None


def date_text(value):
    if not value:
        return ''
    if isinstance(value, datetime):
        return value.astimezone(CHINA).strftime('%Y-%m-%d %H:%M:%S')
    return str(value).strip()


MONTHS = {name: index for index, name in enumerate(
    ('JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'), 1)}


def due_date_text(value):
    """工厂 JIAOQI 来自明细 DELIVERYDATE（DATE 列，写 'YYYY-MM-DD 00:00:00'）。
    镜像只搬了自由文本 DELIVERYDATE1（同列混 9999-99-99 / 99-OCT-99 等占位），
    识别不了就留空，绝不把原文透传给 MES 的 TO_DATE。"""
    if isinstance(value, datetime):
        return value.astimezone(CHINA).strftime('%Y-%m-%d %H:%M:%S')
    text = str(value or '').strip()
    iso = re.fullmatch(r'(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[ T].*)?', text)
    if iso:
        year, month, day = (int(part) for part in iso.groups())
    else:
        dmy = re.fullmatch(r'(\d{1,2})-([A-Za-z]{3})-(\d{2})(?:[ T].*)?', text)
        month = MONTHS.get(dmy.group(2).upper()) if dmy else None
        if not dmy or month is None:
            return ''
        day = int(dmy.group(1))
        short = int(dmy.group(3))
        year = 2000 + short if short < 70 else 1900 + short
    if not 1900 <= year <= 2100:
        return ''
    try:
        return datetime(year, month, day).strftime('%Y-%m-%d 00:00:00')
    except ValueError:
        return ''


def plan_length(values):
    """工厂 CHANGDU 写单缸计划量：束染 NOWPLAN 形如 '13500/13500'（A/B 缸对）取前一段，
    片染是单值直接取用。全 0 表示染色还没排量，不是「单缸 0 米」，留空。"""
    for raw in values or ():
        for part in re.split(r'[/,，;；]', str(raw)):
            segment = number(part)
            if segment is not None and segment > 0:
                return quantity_text(segment)
    return ''


def quantity_text(value):
    n = number(value)
    if n is None:
        return ''
    return str(n.to_integral_value()) if n == n.to_integral_value() else str(n.normalize())


def validate_rows(rows, batch_nos):
    groups = {no: [] for no in batch_nos}
    for row in rows:
        groups[row['batch_no']].append(dict(row))
    for no, tasks in groups.items():
        if not tasks or len({t['plan_id'] for t in tasks}) != 1:
            raise ValueError(f'{no} 缺少唯一正式排产方案，请刷新或处理重复方案')
        if len({t['task_id'] for t in tasks}) != len(tasks):
            raise ValueError(f'{no} 来源明细/订单主表/任务关联不唯一')
        for t in tasks:
            if t['plan_status'] != 'CONFIRMED' or t['lock_state'] != 'LOCKED' or t['task_status'] != 'SCHEDULED':
                operation = str(t.get('operation_name') or t.get('operation_code') or '未知工序')
                state = f"任务状态={t.get('task_status') or '空'}，锁定状态={t.get('lock_state') or '空'}"
                raise ValueError(f'{no} 的{operation}工序不满足派工条件（{state}），不能生成首次派工CSV')
            if not t['start_at'] or not t['end_at'] or t['end_at'] <= t['start_at']:
                raise ValueError(f'{no} 任务计划时窗无效')
            d = t.get('detail') or {}
            if not t.get('source_detail_key') or str(d.get('idkey','')).strip() != t['source_detail_key']:
                raise ValueError(f'{no} 缺少有订单主表的精确订单明细，不能派工')
        if any(t['operation_name'] not in ('整经','球经','片染','束染','分经','浆纱','穿综','上机','织造') for t in tasks):
            raise ValueError(f'{no} 含本次织造边界之外的工序，请先处理旧路线')
        if not any(t['operation_name'] == '织造' for t in tasks):
            raise ValueError(f'{no} 没有织造任务，无法确定完整批次窗口')
        weaving_end = max(t['end_at'] for t in tasks if t['operation_name']=='织造')
        if any(t['end_at'] > weaving_end for t in tasks):
            raise ValueError(f'{no} 前置工序晚于织造结束，请检查正式方案')
        batch_qty = number(tasks[0]['batch_qty'])
        if batch_qty is None or batch_qty <= 0:
            raise ValueError(f'{no} 批次生产数量无效')
        for stage in STAGES:
            stage_tasks = [t for t in tasks if t['operation_name'] == stage]
            if stage_tasks and sum((number(t['member_qty']) or Decimal(0) for t in stage_tasks), Decimal(0)) != batch_qty:
                raise ValueError(f'{no} {stage}成员任务数量与批次生产数量不守恒')
    return groups


def fingerprint(tasks):
    # Extraction timestamps/batch counters are not business dispatch revisions.
    canonical = []
    for task in tasks:
        row = dict(task)
        row['detail'] = {k: v for k, v in task['detail'].items()
                         if not k.startswith('etl_') and k not in ('ora_rowscn',)}
        canonical.append(row)
    return hashlib.sha256(json.dumps(
        {'rule_version': CSV_RULE_VERSION, 'tasks': canonical},
        ensure_ascii=False, sort_keys=True, default=str,
    ).encode()).hexdigest()


def build_csv(groups, revisions):
    result, warnings = [], []
    for no, tasks in groups.items():
        base = tasks[0]; d = base['detail']; rev, exported_at = revisions[no]
        start = min(t['start_at'] for t in tasks)
        end = max(t['end_at'] for t in tasks)
        # Beam selection belongs to the member batch, including its weaving tasks.
        # Repeat the same selected models on every MES stage row for that batch.
        batch_beam_types = '、'.join(sorted({
            beam_type.strip()
            for task in tasks
            for beam_type in (task.get('selected_beam_type') or '').split('、')
            if beam_type.strip()
        }))
        # 工厂 ZHIZAOJIAGONGHU 写织造单位本身（一分厂/三分厂/二分厂(未来工厂)），不带「织造」前缀。
        weaving_workshops = '、'.join(sorted({
            unit for unit in (re.sub(r'^织造\s*', '', t['workshop_name'].strip())
                              for t in tasks
                              if t['operation_name'] == '织造' and t.get('workshop_name')
                              and t['workshop_name'].strip())
            if unit
        }))
        seq = 0
        for stage, stage_name in STAGES.items():
            members = [t for t in tasks if t['operation_name'] == stage]
            if not members:
                continue
            stage_plans = {
                '片染': (base.get('pianran_ganghao'), base.get('pianran_ganghaos'),
                         base.get('pianran_nowplans')),
                '束染': (base.get('shuran_ganghao'), base.get('shuran_ganghaos'),
                         base.get('shuran_nowplans')),
            }
            # 一个品号只走片染或束染；织造行沿用该品号染色计划的缸号与计划量。
            ordered = [stage] if stage in stage_plans else []
            ordered += [name for name in stage_plans if name != stage]
            plan_ganghao, plan_ganghaos, plan_nowplans = next(
                (stage_plans[name] for name in ordered if stage_plans[name][0] or stage_plans[name][2]),
                ('', 0, None))
            changdu = plan_length(plan_nowplans)
            seq += 1
            row = dict.fromkeys(COLUMNS, '')
            row.update(IDKEY=str(uuid5(NAMESPACE, f"{base['tenant_id']}|{base['plan_id']}|{no}|{base['source_detail_key']}|{stage}|{rev}")),
                       GONXUHAOS=str(seq),
                       ORDERNO=base['sales_order_no'], ITEMNO=base['product_code'], ORDERID=str(d.get('batchno') or '').strip(),
                       PONO=d.get('pono') or '', GONGYIBIANMA=d.get('craftcode') or '', GUIGE=d.get('item_c_spec') or '',
                       ITEMBIANHAO={'片染': base.get('pianran_productcode'),
                                    '束染': base.get('shuran_productcode')}.get(stage)
                                   or base.get('pianran_productcode') or base.get('shuran_productcode') or '',
                       ZUZHI=d.get('shangjizuzhi') or '', JIAOQI=due_date_text(d.get('deliverydate1')),
                       # 工厂排产表 JIHUALIANG 恒等于明细计划量（21/21 例），每行都写同一值。
                       JIHUALIANG=quantity_text(base.get('batch_qty')),
                       PEIBUAMOUNT='' if d.get('peibuamount') is None else str(d['peibuamount']), STARTTIME=date_text(start), ENDTIME=date_text(end),
                       STATUS='正常', PLANSTATUS='排产中', PLANTIME=date_text(exported_at), PLANNAME='',
                       GONGXUNAME=stage_name,
                       JITAI=','.join(sorted({t['machine_code'] for t in members if t.get('machine_code')})),
                       CHEJIAN=','.join(sorted({t['workshop_name'] for t in members if t.get('workshop_name')})),
                       ZHOULEI=batch_beam_types,
                       JIHUAZHUANGTAI=INITIAL_STAGE_STATUS[stage],
                       ZHIZAOJIAGONGHU=weaving_workshops,
                       CHANGDU=changdu, GANGHAO=plan_ganghao,
                       DANWEI=d.get('orderunit') or '', YEWUYUAN=base.get('salesperson') or '', RANSELEIXING=d.get('fyproductcode') or '',
                       RUKO=d.get('ruko') or '', PEIBUMENFU=d.get('peibumenfu') or '', KOHAO=d.get('kohao') or '', KOFU=d.get('kofu') or '',
                       BANBENHAO=str(rev), GONGDANDTLID=no)
            for col in ('JIHUAZHUANGTAI','ITEMBIANHAO','GONGYIBIANMA','GUIGE','ZUZHI','JIAOQI','JIHUALIANG','PEIBUAMOUNT','ZHOULEI','JITAI','CHEJIAN','ZHIZAOJIAGONGHU','GANGHAO','CHANGDU'):
                if row[col] == '':
                    warnings.append(f'{no}/{stage_name}: {col}缺失，已留空')
            if plan_ganghaos and plan_ganghaos > 1:
                warnings.append(f'{no}/{stage_name}: 该品号染色计划有 {plan_ganghaos} 个缸号，'
                                f'GANGHAO 取首缸 {plan_ganghao}，其余缸需按批次指定')
            if changdu and changdu != quantity_text(base.get('batch_qty')):
                # 工厂一行一缸：CHANGDU 是单缸量，JIHUALIANG 是整行计划量，多缸时两者不等。
                warnings.append(f'{no}/{stage_name}: CHANGDU 取染色计划单缸 {changdu}，'
                                f'批次总量 {base.get("batch_qty")}，多缸需按缸拆行')
            result.append(row)
    buf = io.StringIO(newline=''); writer = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator='\r\n')
    # 工厂 GONGDANDTLID 全空；GONGDANDTLID 只在本系统内部当成员批次键，不写进下发文件。
    writer.writeheader(); writer.writerows([{**row, 'GONGDANDTLID': ''} for row in result])
    return '\ufeff' + buf.getvalue(), result, warnings


async def export_mes_csv(session, tenant_id, batch_nos, preview=False, operator_id=None,
                         *, include_rows=False, allow_resend=False):
    from .mes_preflight import assert_dispatch_ready
    from .mes_dispatch import register_exports
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
                          {"key": f"formal-schedule:{tenant_id}"})
    batch_nos = list(dict.fromkeys(batch_nos))
    rows = [dict(r, tenant_id=str(tenant_id)) for r in (await session.execute(text(SQL),
             {'tenant_id': tenant_id, 'batch_nos': batch_nos})).mappings().all()]
    try:
        groups = validate_rows(rows, batch_nos)
    except ValueError as exc:
        raise CustomException(msg=str(exc)) from exc
    await assert_dispatch_ready(session, tenant_id, groups)
    if preview:
        return {'ready': True, 'batch_nos': batch_nos, 'mes_connected': False}
    # Serialize revisions per tenant. Audit entries do not freeze plans or acknowledge MES.
    await session.execute(text('SELECT pg_advisory_xact_lock(hashtextextended(:key,0))'), {'key': 'aps-mes-csv:'+str(tenant_id)})
    revisions = {}
    for no, tasks in groups.items():
        digest = fingerprint(tasks)
        last = (await session.execute(text('''SELECT revision,fingerprint,exported_at FROM public.xinlan_mes_csv_export
            WHERE tenant_id=:tenant AND batch_no=:batch ORDER BY revision DESC LIMIT 1'''),
            {'tenant': tenant_id, 'batch': no})).mappings().first()
        if last and last['fingerprint'] == digest:
            revisions[no] = (last['revision'], last['exported_at'])
        else:
            rev = last['revision']+1 if last else 1
            at = datetime.now(CHINA)
            await session.execute(text('''INSERT INTO public.xinlan_mes_csv_export
                (tenant_id,batch_no,revision,fingerprint,exported_at) VALUES (:tenant,:batch,:rev,:digest,:at)'''),
                {'tenant': tenant_id, 'batch': no, 'rev': rev, 'digest': digest, 'at': at})
            revisions[no] = (rev, at)
    content, exported, warnings = build_csv(groups, revisions)
    records=await register_exports(session,tenant_id,groups,revisions,exported,warnings,operator_id,
                                   allow_resend=allow_resend)
    result = {'dispatch_records':records,'csv': content, 'filename': 'APS_MES_'+datetime.now(CHINA).strftime('%Y%m%d_%H%M%S')+'.csv',
              'row_count': len(exported), 'warnings': warnings, 'mes_connected': False, 'export_only': True}
    if include_rows:
        # 下发MES复用同一份导出内容：行、版本号与派工记录必须来自同一次计算。
        result['rows'] = exported
        result['revisions'] = {no: rev for no, (rev, _at) in revisions.items()}
    return result
