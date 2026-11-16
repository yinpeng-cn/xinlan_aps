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

from . import mes_numbering

COLUMNS = "IDKEY GONXUHAOS ORDERNO PONO ORDERID ITEMNO ITEMBIANHAO GONGYIBIANMA GUIGE ZUZHI JIAOQI JIHUALIANG STARTTIME ENDTIME SHENGCHANJINDU STATUS MEMO PLANTIME PLANNAME GONGXUNAME ZHOULEI CHEJIAN JITAI DANWEI YEWUYUAN RANSELEIXING PEIBUAMOUNT PLANSTATUS PLANSEQ GONGXUCHANLIANG GONGXUCHANLIANGFEN1 GONGXUCHANLIANGFEN2 GONGXUCHANLIANGFEN3 GONGXUCHANLIANGFEN4 GONGXUCHANLIANGFEN5 JIHUAZHUANGTAI ZHIZAOJIAGONGHU ZHENGLICHEJIAN GANGHAO CHANGDU RUKO PEIBUMENFU KOHAO KOFU DAILIIDKEY GANGCI BANBENHAO JIANGRANLENGTH GONGDANID GONGDANDTLID".split()
NAMESPACE = UUID('d229c10e-c8f0-5d7f-9dc3-2278ae68d95d')
# MES 主生产计划只认织造/片染/束染三种工序行；每个生产批次只出其中一行，取路线 seq_no 最靠前的那个。
STAGES = {'织造': '织造工序', '片染': '片染工序', '束染': '束染工序'}
CHINA = ZoneInfo('Asia/Shanghai')
CSV_RULE_VERSION = 'APS-MES-CSV-20261110-12'


def erp_idkey(tenant_id, batch_no, stage):
    """ERP 主键 = 租户+生产批次+工序；同一批次同一工序在 MES 永远只有一行，
    重排后原地更新而不是堆叠新行，回执也能按它反查回批次。"""
    return str(uuid5(NAMESPACE, f'APS-ERPPLAN|{tenant_id}|{batch_no}|{stage}')).replace('-', '').upper()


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
 p.version plan_version,p.manual_change_seq,p.generated_at plan_generated_at,p.status plan_status,t.status task_status,t.lock_state,
 t.start_at,t.end_at,mem.member_qty,op.operation_name,op.operation_code,pop.seq_no operation_seq,
 m.machine_code,w.workshop_name,beam.beam_types selected_beam_type,
 so.sales_order_no,pd.product_code,sol.source_detail_key,to_jsonb(d) detail,h.salesname salesperson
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


def day_text(value):
    """工厂 STARTTIME/ENDTIME 是 DATE 且只到日（零点），带时分秒没有意义。"""
    if not value:
        return ''
    if isinstance(value, datetime):
        return value.astimezone(CHINA).strftime('%Y-%m-%d')
    text = str(value).strip()
    m = re.match(r'(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})', text)
    return f'{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}' if m else text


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


def quantity_text(value):
    n = number(value)
    if n is None:
        return ''
    return str(n.to_integral_value()) if n == n.to_integral_value() else str(n.normalize())


def peibu_text(value):
    """工厂 PEIBUMENFU 写成整数（206、161），镜像里带 .0；非数值原样保留。"""
    n = number(value)
    if n is None:
        return '' if value in (None, '') else str(value).strip()
    return quantity_text(n)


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
            if not t.get('source_detail_key') or str(d.get('idkey', '')).strip() != t['source_detail_key']:
                raise ValueError(f'{no} 缺少有订单主表的精确订单明细，不能派工')
        if any(t['operation_name'] not in ('整经', '球经', '片染', '束染', '分经', '浆纱', '穿综', '上机', '织造') for t in tasks):
            raise ValueError(f'{no} 含本次织造边界之外的工序，请先处理旧路线')
        if not any(t['operation_name'] == '织造' for t in tasks):
            raise ValueError(f'{no} 没有织造任务，无法确定完整批次窗口')
        weaving_end = max(t['end_at'] for t in tasks if t['operation_name'] == '织造')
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


def first_stage(tasks):
    """该批次唯一主生产计划行所用的工序：路线 seq_no 最靠前的可下发工序。"""
    first = min((t for t in tasks if t['operation_name'] in STAGES),
                key=lambda t: (t['operation_seq'] if t.get('operation_seq') is not None else 10 ** 6,
                               list(STAGES).index(t['operation_name'])))
    return first['operation_name'], STAGES[first['operation_name']]


def build_csv(groups, revisions, existing=None):
    """existing：`mes_numbering.plan(ERP现值, 已发序号台账)`；传 None 时本次按顺序从 1 起编号。"""
    result, warnings = [], []
    for no, tasks in groups.items():
        base = tasks[0]; d = base['detail']; _rev, exported_at = revisions[no]
        # 工厂 JITAI/CHEJIAN 是浆染侧的两列（字典名即「浆染机台」「浆染车间名称」），
        # 织造工序行也写染色任务的那台机、那个车间（47 行 0 例外）。
        dye_machines = ','.join(sorted({
            t['machine_code'] for t in tasks
            if t['operation_name'] in ('片染', '束染') and t.get('machine_code')}))
        if not dye_machines:
            warnings.append(f'{no}: 没有染色任务，JITAI 按本工序机台填写')
        # Beam selection belongs to the member batch, including its weaving tasks.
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
        # 一条生产批次只出一条主生产计划行：工序取路线 seq_no 最靠前的可下发工序。
        stage, stage_name = first_stage(tasks)
        members = [t for t in tasks if t['operation_name'] == stage]
        # 工厂每行写该行自己工序的计划起止日，不是整批窗口（47 行实测）。
        start = min(t['start_at'] for t in members)
        end = max(t['end_at'] for t in members)
        # 录入编码只取明细 LURUBIANMA，缺失留空并告警，不用染色计划 PRODUCTCODE 顶替。
        item_code = str(d.get('lurubianma') or '').strip()
        idkey = erp_idkey(base['tenant_id'], no, stage_name)
        row = dict.fromkeys(COLUMNS, '')
        row.update(IDKEY=idkey,
                   ORDERNO=base['sales_order_no'], ITEMNO=base['product_code'], ORDERID=str(d.get('batchno') or '').strip(),
                   PONO=d.get('pono') or '', GONGYIBIANMA=d.get('craftcode') or '', GUIGE=d.get('item_c_spec') or '',
                   ITEMBIANHAO=item_code,
                   ZUZHI=d.get('shangjizuzhi') or '', JIAOQI=due_date_text(d.get('deliverydate1')),
                   # JIHUALIANG = 该生产批次的批次数量。
                   JIHUALIANG=quantity_text(base.get('batch_qty')),
                   PEIBUAMOUNT='' if d.get('peibuamount') is None else str(d['peibuamount']),
                   STARTTIME=day_text(start), ENDTIME=day_text(end),
                   STATUS='正常', PLANSTATUS='排产中', MEMO='APS',
                   # 工厂 PLANTIME 是计划生成日；没有方案时间才退回导出时间。
                   PLANTIME=date_text(base.get('plan_generated_at') or exported_at), PLANNAME='',
                   GONGXUNAME=stage_name,
                   JITAI=dye_machines or ','.join(sorted({t['machine_code'] for t in members if t.get('machine_code')})),
                   CHEJIAN=','.join(sorted({t['workshop_name'] for t in members if t.get('workshop_name')})),
                   ZHOULEI=batch_beam_types,
                   # 下发即未计划：后续工艺由工厂在 ERP 主生产计划里自行排。
                   JIHUAZHUANGTAI='未计划',
                   ZHIZAOJIAGONGHU=weaving_workshops,
                   CHANGDU='', GANGHAO='',
                   DANWEI=d.get('orderunit') or '', YEWUYUAN=base.get('salesperson') or '', RANSELEIXING=d.get('fyproductcode') or '',
                   RUKO=d.get('ruko') or '', PEIBUMENFU=peibu_text(d.get('peibumenfu')), KOHAO=d.get('kohao') or '', KOFU=d.get('kofu') or '',
                   BANBENHAO='1', GONGDANDTLID=no)
        for col in ('ITEMBIANHAO', 'GONGYIBIANMA', 'GUIGE', 'ZUZHI', 'JIAOQI', 'JIHUALIANG', 'PEIBUAMOUNT', 'ZHOULEI', 'JITAI', 'CHEJIAN', 'ZHIZAOJIAGONGHU'):
            if row[col] == '':
                warnings.append(f'{no}/{stage_name}: {col}缺失，已留空')
        result.append(row)
    # 工厂 GONXUHAOS = 同一订单产品导入的第几个批次：ERP 已有的行沿用现号，
    # 被工厂删掉的行按台账取回原号（原号被别人占了就往后顺位），全新的批次接最大值往后。
    mes_numbering.renumber(result, existing)
    buf = io.StringIO(newline=''); writer = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator='\r\n')
    # 工厂 GONGDANDTLID 全空；GONGDANDTLID 只在本系统内部当成员批次键，不写进下发文件。
    writer.writeheader(); writer.writerows([{**row, 'GONGDANDTLID': ''} for row in result])
    return '\ufeff' + buf.getvalue(), result, warnings


async def export_mes_csv(session, tenant_id, batch_nos, preview=False, operator_id=None,
                         *, include_rows=False, allow_resend=False, persist_records=True):
    from .mes_dispatch import register_exports
    from .mes_preflight import assert_dispatch_ready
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
    await session.execute(text('SELECT pg_advisory_xact_lock(hashtextextended(:key,0))'), {'key': 'aps-mes-csv:' + str(tenant_id)})
    revisions = {}
    for no, tasks in groups.items():
        digest = fingerprint(tasks)
        last = (await session.execute(text('''SELECT revision,fingerprint,exported_at FROM public.xinlan_mes_csv_export
            WHERE tenant_id=:tenant AND batch_no=:batch ORDER BY revision DESC LIMIT 1'''),
            {'tenant': tenant_id, 'batch': no})).mappings().first()
        if last and last['fingerprint'] == digest:
            revisions[no] = (last['revision'], last['exported_at'])
        else:
            rev = last['revision'] + 1 if last else 1
            at = datetime.now(CHINA)
            await session.execute(text('''INSERT INTO public.xinlan_mes_csv_export
                (tenant_id,batch_no,revision,fingerprint,exported_at) VALUES (:tenant,:batch,:rev,:digest,:at)'''),
                {'tenant': tenant_id, 'batch': no, 'rev': rev, 'digest': digest, 'at': at})
            revisions[no] = (rev, at)
    # GONXUHAOS 以 ERP 现值为准；ERP 行被工厂删了则按 APS 的「已发序号台账」取回原号。
    keys = []
    for tasks in groups.values():
        base = tasks[0]
        keys.append((str(base.get('sales_order_no') or ''), str(base.get('product_code') or '')))
    keys = list(dict.fromkeys(keys))
    issued = await mes_numbering.ledger(session, tenant_id, keys)
    try:
        erp_rows = await mes_numbering.fetch_rows(tenant_id, keys)
        existing = mes_numbering.plan(mes_numbering.numbering(erp_rows), issued)
        numbering_warning = None
    except mes_numbering.NumberingUnavailable as exc:
        erp_rows = None
        existing = mes_numbering.plan({}, issued) if issued else None
        suffix = '；本次按已发序号台账续号' if issued else '；本次GONXUHAOS按导出顺序从1起编号'
        numbering_warning = f'{exc.msg}{suffix}'
    content, exported, warnings = build_csv(groups, revisions, existing)
    if numbering_warning:
        warnings.insert(0, numbering_warning)
    # 导出派工只产出文件，不建立下发记录：记录代表「已下发MES」，由下发流程自己落库。
    records = await register_exports(session, tenant_id, groups, revisions, exported, warnings, operator_id,
                                   allow_resend=allow_resend) if persist_records else []
    result = {'dispatch_records': records, 'csv': content, 'filename': 'APS_MES_' + datetime.now(CHINA).strftime('%Y%m%d_%H%M%S') + '.csv',
              'row_count': len(exported), 'warnings': warnings, 'mes_connected': False, 'export_only': True}
    if include_rows:
        # 下发MES复用同一份导出内容：行、版本号与派工记录必须来自同一次计算。
        result['rows'] = exported
        result['revisions'] = {no: rev for no, (rev, _at) in revisions.items()}
        # 下发前核对复用同一次 ERP 读取，不再多发一次请求；读不到时为 None（已写进 warnings）。
        result['erp_rows'] = erp_rows
    return result