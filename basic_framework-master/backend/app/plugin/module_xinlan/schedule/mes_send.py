"""Real MES dispatch: push the exported packet to Node-RED, which MERGEs it into
ERPUSER.X_CUSTOMORDERPLAN.

The packet is the export content itself (same rows, same revision). One HTTP
request per dispatch record keeps each batch atomic: Node-RED runs every MERGE
of a batch in a single PL/SQL block with one COMMIT.
"""
from collections import defaultdict
import json
from uuid import uuid4, uuid5

import httpx
from sqlalchemy import text

from app.config.setting import settings
from app.core.exceptions import CustomException

from .mes_export import NAMESPACE, export_mes_csv

# 工序号：与工厂排产表一致，按行号编 1..N——织造行是基础行恒为 1，染色行随后追加。
STAGE_SEQUENCE = ('织造工序', '片染工序', '束染工序', '分经工序', '浆纱工序', '穿综工序', '上机工序')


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


def _erp_idkey(tenant_id, batch_no, stage):
    # 跨版本稳定：同一批次同一工序在ERP只有一行，重排后原地更新而不是堆叠新行。
    return str(uuid5(NAMESPACE, f'APS-ERPPLAN|{tenant_id}|{batch_no}|{stage}')).replace('-', '').upper()


def _erp_rows(tenant_id, batch_no, rows):
    stages = {row.get('GONGXUNAME') for row in rows}
    sequence = [name for name in STAGE_SEQUENCE if name in stages] or sorted(stages - {None})
    order = {name: index + 1 for index, name in enumerate(sequence)}
    prepared, derived = [], []
    for row in rows:
        item = dict(row)
        item['IDKEY'] = _erp_idkey(tenant_id, batch_no, item.get('GONGXUNAME') or '')
        # 工厂排产表 GONGDANDTLID 全空；批次归属由 IDKEY/ORDERID 表达。
        item['GONGDANDTLID'] = ''
        if not str(item.get('GONXUHAOS') or '').strip():
            item['GONXUHAOS'] = order.get(item.get('GONGXUNAME'), 1)
            derived.append(item.get('GONGXUNAME') or '')
        prepared.append(item)
    return prepared, derived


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
    _endpoint()  # 未配置服务时先失败，不要先建出版本再报错
    exported = await export_mes_csv(session, tenant_id, batch_nos, False, operator_id,
                                    include_rows=True, allow_resend=True)
    by_batch = defaultdict(list)
    for row in exported.get('rows') or []:
        by_batch[row['GONGDANDTLID']].append(row)
    sent, failures, derived_fields = [], [], set()
    rows_written = 0
    unreachable = None
    for record in exported.get('dispatch_records') or []:
        batch_no = record['batchNo']
        rows, derived = _erp_rows(tenant_id, batch_no, by_batch.get(batch_no) or [])
        derived_fields.update(derived)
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
            'rows': rows,
        }
        try:
            body = await _push(packet)
        except CustomException as exc:
            if exc.status_code == 504:
                # 超时＝写入结果未知：保持 EXPORTED，提示人工核对，绝不自动重发。
                unreachable = exc.msg
            else:
                # 连接失败或Node-RED明确报错时整个PL/SQL块已回滚，标记失败可重试。
                await _mark(session, tenant_id, record['id'], 'FAILED', [r['IDKEY'] for r in rows])
            failures.append({'batch_no': batch_no, 'dispatch_no': record['id'], 'message': exc.msg})
            continue
        await _mark(session, tenant_id, record['id'], 'SENT', [r['IDKEY'] for r in rows])
        rows_written += len(rows)
        sent.append({'batch_no': batch_no, 'dispatch_no': record['id'],
                     'rows': len(rows), 'revision': packet['revision'],
                     'message': body.get('message')})
    ok = not failures
    message = (f'已下发{len(sent)}个批次、{rows_written}行到ERP排产表' if ok else
               f'{len(sent)}个批次已写入ERP，{len(failures)}个失败：'
               + '；'.join(f"{f['batch_no']} {f['message']}" for f in failures[:3]))
    return {
        'ok': ok, 'sent': len(sent), 'failed': len(failures), 'rows_written': rows_written,
        'batches': sent, 'failures': failures,
        'derived_fields': sorted(derived_fields),
        'warnings': exported.get('warnings') or [],
        'message': message,
    }
