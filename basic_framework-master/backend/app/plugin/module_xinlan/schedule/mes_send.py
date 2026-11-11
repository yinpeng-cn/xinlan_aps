"""Real MES dispatch: push the exported packet to Node-RED, which MERGEs it into
ERPUSER.X_CUSTOMORDERPLAN.

The packet is the export content itself (same rows, same revision). One HTTP
request per dispatch record keeps each batch atomic: Node-RED runs every MERGE
of a batch in a single PL/SQL block with one COMMIT.
"""
import json
from collections import defaultdict
from uuid import uuid4

import httpx
from sqlalchemy import text

from app.config.setting import settings
from app.core.exceptions import CustomException

from .mes_export import erp_idkey, export_mes_csv


def _endpoint():
    url = settings.XINLAN_MES_HOOK_URL.strip()
    # 默认沿用迁移钩子令牌，避免再分发一份密钥；Node-RED 侧允许 APS_MES_PUSH_TOKEN 覆盖。
    token = (settings.XINLAN_MES_HOOK_TOKEN or settings.XINLAN_SYNC_HOOK_TOKEN).strip()
    if not url or not token:
        raise CustomException(msg='尚未配置MES下发服务，请配置Node-RED地址(XINLAN_MES_HOOK_URL)及令牌', status_code=503)
    return url, token


async def _push(packet):
    url, token = _endpoint()
    try:
        async with httpx.AsyncClient(timeout=30, trust_env=False, follow_redirects=False) as client:
            response = await client.post(
                url, json=packet, headers={'X-APS-Mes-Key': token, 'Accept': 'application/json'}
            )
    except httpx.TimeoutException:
        # 超时无法判断ERP是否已写入，不能标记失败，更不能自动重发。
        raise CustomException(
            msg='MES下发服务响应超时，ERP写入结果未知；请先到ERP排产表核对，勿重复下发', status_code=504
        ) from None
    except httpx.HTTPError:
        raise CustomException(msg='无法连接MES下发服务，请检查Node-RED运行状态及网络', status_code=502) from None
    if response.status_code in (401, 403):
        raise CustomException(msg='MES下发服务认证失败，请检查Node-RED令牌配置', status_code=502)
    if response.status_code == 503:
        raise CustomException(msg='MES下发服务未就绪（令牌未配置或写入未启用），请检查Node-RED', status_code=503)
    try:
        body = response.json()
    except ValueError:
        raise CustomException(msg='MES下发服务响应格式异常，请检查Node-RED流程版本', status_code=502) from None
    if not isinstance(body, dict) or body.get('ok') is not True:
        detail = body.get('message') if isinstance(body, dict) else None
        raise CustomException(msg=detail or 'MES下发服务未接受请求，请检查Node-RED运行日志', status_code=502)
    return body


def _key(row):
    return str(row.get('IDKEY') or '').strip().upper()


def _erp_rows(tenant_id, batch_no, rows):
    prepared = []
    for row in rows:
        item = dict(row)
        item['IDKEY'] = erp_idkey(tenant_id, batch_no, item.get('GONGXUNAME') or '')
        # 工厂排产表 GONGDANDTLID 全空；批次归属由 IDKEY/ORDERID 表达。
        item['GONGDANDTLID'] = ''
        prepared.append(item)
    return prepared


async def _mark(session, tenant_id, dispatch_no, status, row_ids):
    attempt = await session.scalar(text('''UPDATE public.xinlan_mes_csv_dispatch
        SET status=:s, attempt=attempt+1, updated_at=now()
        WHERE tenant_id=:t AND dispatch_no=:d RETURNING attempt'''),
        dict(s=status, t=tenant_id, d=dispatch_no))
    if attempt is None:
        return
    await session.execute(text('''INSERT INTO public.xinlan_mes_csv_dispatch_attempt
        (tenant_id,dispatch_no,attempt,row_ids) VALUES (:t,:d,:a,CAST(:ids AS jsonb))
        ON CONFLICT DO NOTHING'''),
        dict(t=tenant_id, d=dispatch_no, a=attempt, ids=json.dumps(row_ids)))


async def send_mes(session, tenant_id, batch_nos, operator_id=None):
    from . import mes_numbering, mes_verify

    _endpoint()  # 未配置服务时先失败，不要先建出版本再报错
    exported = await export_mes_csv(session, tenant_id, batch_nos, False, operator_id,
                                    include_rows=True, allow_resend=True)
    rows = exported.get('rows') or []
    by_batch = defaultdict(list)
    for row in rows:
        by_batch[row['GONGDANDTLID']].append(row)
    warnings = list(exported.get('warnings') or [])
    erp_rows = exported.get('erp_rows')
    verification = {'pre': None, 'post': None}
    verify_warnings = []
    blocked, existing = {}, set()
    if erp_rows is not None:
        # 方向一：APS 行 → ERP 行。IDKEY 落在别的订单产品上就不能写，否则会改掉别人的行。
        known = await mes_verify.known_batches(
            session, tenant_id, [(row['ORDERNO'], row['ITEMNO']) for row in rows])
        pre = mes_verify.compare(rows, erp_rows, mes_verify.candidates(tenant_id, known))
        verification['pre'] = pre
        verify_warnings = mes_verify.warnings(pre)
        warnings.extend(verify_warnings)
        for conflict in pre['conflicts']:
            blocked.setdefault(conflict['batch_no'], conflict)
        existing = {item['IDKEY'] for item in pre['skipped']}
        # ERP 已有的行顺手把现号落进台账：将来工厂把那行删了，重导还能取回同一个号。
        await mes_numbering.reserve(
            session, tenant_id, [r for r in rows if _key(r) in existing])
    # 工厂只给查询/新增权限：ERP 已存在的 IDKEY 一律不再推，避免撞主键连累同包新批次。
    push_ids = {_key(row) for row in rows
                if row['GONGDANDTLID'] not in blocked and _key(row) not in existing}
    to_push = [row for row in rows if _key(row) in push_ids]
    sent, failures, already = [], [], []
    rows_written = 0
    unreachable = None
    for record in exported.get('dispatch_records') or []:
        batch_no = record['batchNo']
        batch_rows = _erp_rows(tenant_id, batch_no,
                               [row for row in by_batch.get(batch_no) or [] if _key(row) in push_ids])
        if batch_no in blocked:
            conflict = blocked[batch_no]
            reason = (f"ERP行{conflict['IDKEY']}已属于{conflict['erp_ORDERNO']}/{conflict['erp_ITEMNO']}，"
                      f"与{conflict['ORDERNO']}/{conflict['ITEMNO']}不是同一订单产品，已阻断，需人工核对")
            await _mark(session, tenant_id, record['id'], 'FAILED', [r['IDKEY'] for r in batch_rows])
            failures.append({'batch_no': batch_no, 'dispatch_no': record['id'], 'message': reason})
            continue
        if not batch_rows:
            already.append({'batch_no': batch_no, 'dispatch_no': record['id'],
                            'message': 'ERP已有该批次行，未重复下发；内容需更正请工厂在ERP修改'})
            continue
        if unreachable:
            failures.append({'batch_no': batch_no, 'dispatch_no': record['id'], 'message': unreachable})
            continue
        packet = {
            'request_id': str(uuid4()),
            'tenant_id': str(tenant_id),
            'operator_id': operator_id,
            'dispatch_no': record['id'],
            'batch_no': batch_no,
            'revision': exported.get('revisions', {}).get(batch_no),
            'rows': batch_rows,
        }
        try:
            body = await _push(packet)
        except CustomException as exc:
            if exc.status_code == 504:
                # 超时＝写入结果未知：记录落成「下发中」保留在抽屉里等人工核对，绝不自动重发。
                await _mark(session, tenant_id, record['id'], 'SENDING', [r['IDKEY'] for r in batch_rows])
                unreachable = exc.msg
            else:
                # 连接失败或Node-RED明确报错时整个PL/SQL块已回滚，标记失败可重试。
                await _mark(session, tenant_id, record['id'], 'FAILED', [r['IDKEY'] for r in batch_rows])
            failures.append({'batch_no': batch_no, 'dispatch_no': record['id'], 'message': exc.msg})
            continue
        await _mark(session, tenant_id, record['id'], 'SENT', [r['IDKEY'] for r in batch_rows])
        # 写入成功才落台账：失败的包不该占掉一个序号。
        await mes_numbering.reserve(session, tenant_id,
                                    [row for row in by_batch.get(batch_no) or [] if _key(row) in push_ids],
                                    record['id'])
        rows_written += len(batch_rows)
        sent.append({'batch_no': batch_no, 'dispatch_no': record['id'],
                     'rows': len(batch_rows), 'revision': packet['revision'],
                     'message': body.get('message')})
    pushed = to_push
    post_warning = None
    if pushed and not unreachable and erp_rows is not None:
        # 方向二：ERP 回读 → 本次下发行。写没写进去以回读为准，不信 Node-RED 的成功报文。
        try:
            keys = list({(row['ORDERNO'], row['ITEMNO']) for row in pushed})
            confirmed = mes_verify.confirm(pushed, await mes_numbering.fetch_rows(tenant_id, keys))
        except mes_numbering.NumberingUnavailable as exc:
            post_warning = f'{exc.msg}；下发后未回读ERP，请人工核对排产表'
            warnings.append(post_warning)
        else:
            verification['post'] = confirmed
            sent_batches = {item['batch_no'] for item in sent}
            bad = {item['batch_no'] for item in confirmed['missing'] + confirmed['mismatch']} & sent_batches
            if bad:
                kept = []
                for item in sent:
                    if item['batch_no'] not in bad:
                        kept.append(item)
                        continue
                    await _mark(session, tenant_id, item['dispatch_no'], 'FAILED',
                                [r['IDKEY'] for r in by_batch.get(item['batch_no']) or []])
                    failures.append({'batch_no': item['batch_no'], 'dispatch_no': item['dispatch_no'],
                                     'message': 'ERP回读与下发不一致，已标失败可重试'})
                sent = kept
                rows_written = sum(item['rows'] for item in sent)
    ok = not failures
    message = (f'已下发{len(sent)}个批次、{rows_written}行到ERP排产表' if ok else
               f'{len(sent)}个批次已写入ERP，{len(failures)}个失败：'
               + '；'.join(f"{f['batch_no']} {f['message']}" for f in failures[:3]))
    if already:
        message += f'；{len(already)}个批次ERP已有行，未重复下发'
    if verification['pre'] is not None:
        message += '；' + mes_verify.summary(verification['pre'], verification['post'])
    else:
        message += '；ERP序号查询不可用，GONXUHAOS按本次导出顺序编号，未做双向核对'
    notes = ([post_warning] if post_warning else []) + verify_warnings
    message += ''.join(f'；{note}' for note in notes)
    return {
        'ok': ok, 'sent': len(sent), 'failed': len(failures), 'rows_written': rows_written,
        'batches': sent, 'failures': failures, 'already_in_erp': already,
        'warnings': warnings, 'verification': verification,
        'message': message,
    }
