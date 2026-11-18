"""读取 ERP 排产表现有行 + APS 侧的已发序号台账。

三个用途：
1. GONXUHAOS 是「相同订单产品导入了第几个的批次」，跨批次续号必须看 ERP 现值；
   APS 不排定序号，只在真正写入 ERP 成功后把发出去的号记进 `xinlan_mes_erp_sequence`。
2. 工厂侧只有查询/新增权限，行写进去后 APS 改不了；工厂把某行删了以后重导，
   ERP 已不记得它原来的号，靠台账还原（b2 首发是 1 ⇒ 永远 1）。
3. APS 与 ERP 双向核对复用同一批 ERP 行（见 mes_verify）。
查不到时调用方降级为本次导出顺序编号并告警，不能让序号问题挡住派工。
"""
import httpx
from sqlalchemy import text

from app.config.setting import settings
from app.core.exceptions import CustomException


class NumberingUnavailable(CustomException):
    pass


def _endpoint():
    url = settings.XINLAN_MES_GONXUHAOS_URL.strip()
    if not url:
        hook = settings.XINLAN_MES_HOOK_URL.strip().rstrip('/')
        if hook.endswith('/aps-mes-dispatch'):
            url = hook[:-len('/aps-mes-dispatch')] + '/aps-mes-gonxuhaos'
    # 与下发共用令牌，Node-RED 侧同样允许 APS_MES_PUSH_TOKEN 覆盖。
    token = (settings.XINLAN_MES_HOOK_TOKEN or settings.XINLAN_SYNC_HOOK_TOKEN).strip()
    if not url or not token:
        raise NumberingUnavailable(msg='未配置ERP序号查询（XINLAN_MES_GONXUHAOS_URL）')
    return url, token


async def fetch_rows(tenant_id, keys):
    """keys: [(订单号, 品号), ...]；返回这些订单产品在 ERP 排产表里的现有行（列名大写）。"""
    url, token = _endpoint()
    payload = {'tenant_id': str(tenant_id),
               'keys': [{'order_no': str(order or ''), 'item_no': str(item or '')}
                        for order, item in keys]}
    try:
        async with httpx.AsyncClient(timeout=15, trust_env=False, follow_redirects=False) as client:
            response = await client.post(url, json=payload,
                                         headers={'X-APS-Mes-Key': token, 'Accept': 'application/json'})
    except httpx.HTTPError as exc:
        raise NumberingUnavailable(msg=f'ERP序号查询连接失败（{type(exc).__name__}）') from None
    if response.status_code != 200:
        raise NumberingUnavailable(msg=f'ERP序号查询返回 HTTP {response.status_code}')
    try:
        body = response.json()
    except ValueError:
        raise NumberingUnavailable(msg='ERP序号查询响应不是JSON') from None
    if not isinstance(body, dict) or body.get('ok') is not True:
        detail = body.get('message') if isinstance(body, dict) else None
        raise NumberingUnavailable(msg=f'ERP序号查询未成功：{detail or "响应缺少ok"}')
    rows = []
    for row in body.get('rows') or []:
        if not isinstance(row, dict):
            continue
        rows.append({str(k).upper(): v for k, v in row.items()})
    return rows


async def fetch(tenant_id, keys):
    """返回 {(订单号大写, 品号大写): {'max': n, 'by_idkey': {IDKEY: n}}}。"""
    return numbering(await fetch_rows(tenant_id, keys))


async def ledger(session, tenant_id, keys):
    """APS 台账里已发出去的号（ERP 行被工厂删了也能还原原号），形状同 numbering()。"""
    pairs = {(str(order or '').strip().upper(), str(item or '').strip().upper()) for order, item in keys}
    pairs.discard(('', ''))
    result = {}
    if not pairs:
        return result
    orders, items = [], []
    for order, item in sorted(pairs):
        orders.append(order)
        items.append(item)
    rows = (await session.execute(text("""
        SELECT order_no, item_no, idkey, gonxuhaos
          FROM public.xinlan_mes_erp_sequence
         WHERE tenant_id=:t
           AND EXISTS (SELECT 1 FROM unnest(CAST(:orders AS text[]), CAST(:items AS text[])) AS k(o,p)
                        WHERE upper(trim(order_no))=k.o AND upper(trim(item_no))=k.p)
         ORDER BY gonxuhaos
        """), {'t': str(tenant_id), 'orders': orders, 'items': items})).mappings().all()
    for row in rows:
        key = (str(row['order_no']).strip().upper(), str(row['item_no']).strip().upper())
        state = result.setdefault(key, {'max': 0, 'by_idkey': {}})
        value = int(row['gonxuhaos'])
        state['max'] = max(state['max'], value)
        state['by_idkey'][str(row['idkey']).strip().upper()] = value
    return result


def plan(erp_state, issued_state=None):
    """把 ERP 现值与 APS 台账合成发号依据。

    erp：ERP 里现存的行（IDKEY→号），这些号视为「已占用」；
    issued：台账里该 IDKEY 第一次被写成时的号（行被工厂删了也还认）。
    """
    result = {}
    for key in set(erp_state or {}) | set(issued_state or {}):
        erp = (erp_state or {}).get(key) or {}
        issued = (issued_state or {}).get(key) or {}
        result[key] = {'erp': dict(erp.get('by_idkey') or {}),
                       'issued': dict(issued.get('by_idkey') or {}),
                       'used': {int(v) for v in (erp.get('by_idkey') or {}).values()},
                       'max': int(erp.get('max') or 0)}
    return result


async def reserve(session, tenant_id, rows, dispatch_no=None):
    """写入 ERP 成功后落台账，记的是「这一行此刻在 ERP 用哪个号」。
    原号被占而顺位过的行要覆盖旧记录，否则台账会停在拿不回来的老号上。"""
    for row in rows:
        number = str(row.get('GONXUHAOS') or '').strip()
        if not number.isdigit():
            continue
        await session.execute(text("""
            INSERT INTO public.xinlan_mes_erp_sequence
                (tenant_id,idkey,batch_no,stage,order_no,item_no,gonxuhaos,dispatch_no)
            VALUES (:t,:idkey,:batch,:stage,:order_no,:item_no,:n,:dispatch)
            ON CONFLICT (tenant_id,idkey) DO UPDATE
                SET gonxuhaos=EXCLUDED.gonxuhaos, stage=EXCLUDED.stage,
                    order_no=EXCLUDED.order_no, item_no=EXCLUDED.item_no,
                    dispatch_no=EXCLUDED.dispatch_no, written_at=now()"""),
            dict(t=str(tenant_id), idkey=str(row.get('IDKEY') or '').strip().upper(),
                 batch=str(row.get('GONGDANDTLID') or '').strip(),
                 stage=str(row.get('GONGXUNAME') or '').strip(),
                 order_no=str(row.get('ORDERNO') or '').strip().upper(),
                 item_no=str(row.get('ITEMNO') or '').strip().upper(),
                 n=int(number), dispatch=dispatch_no))


def numbering(rows):
    """把 ERP 现有行折算成续号所需的 {订单产品: {'max': n, 'by_idkey': {IDKEY: n}}}。"""
    result = {}
    for row in rows:
        key = (str(row.get('ORDERNO') or '').strip().upper(),
               str(row.get('ITEMNO') or '').strip().upper())
        state = result.setdefault(key, {'max': 0, 'by_idkey': {}})
        text = str(row.get('GONXUHAOS') or '').strip()
        if not text.isdigit():
            continue
        value = int(text)
        state['max'] = max(state['max'], value)
        idkey = str(row.get('IDKEY') or '').strip().upper()
        if idkey:
            state['by_idkey'][idkey] = value
    return result


def renumber(rows, state):
    """就地写 GONXUHAOS，优先级：
    1. ERP 已有这个 IDKEY ⇒ 用它现存的号；
    2. 否则用台账里的原号（工厂删行后重导仍是原来那个号），原号被现存行占了就逐个往后顺位；
    3. 台账也没有 ⇒ 该订单产品现有最大值 +1，同样跳过被占用的号。
    占用只看 ERP 现存行：被删掉的号视为空出来，可以被原主取回。
    本轮内的分配只记在 state 的副本上：同一份 ERP 现值重复导出多少次都拿到同一个号。"""
    working = {key: {'erp': dict(value.get('erp') or {}), 'issued': dict(value.get('issued') or {}),
                     'used': set(value.get('used') or ()), 'max': int(value.get('max') or 0)}
               for key, value in (state or {}).items()}
    for row in rows:
        key = (str(row.get('ORDERNO') or '').strip().upper(),
               str(row.get('ITEMNO') or '').strip().upper())
        idkey = str(row.get('IDKEY') or '').strip().upper()
        current = working.setdefault(key, {'erp': {}, 'issued': {}, 'used': set(), 'max': 0})
        if idkey in current['erp']:
            number = int(current['erp'][idkey])
        else:
            issued = current['issued'].get(idkey)
            number = int(current['max'] or 0) + 1 if issued is None else int(issued)
            while number in current['used']:
                number += 1
            current['issued'][idkey] = number
        current['used'].add(number)
        row['GONXUHAOS'] = str(number)
    return rows
