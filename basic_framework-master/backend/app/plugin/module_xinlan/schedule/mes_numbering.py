"""读取 ERP 排产表现有行。

两个用途共用一次只读查询：
1. GONXUHAOS 是「相同订单产品导入了第几个的批次」，跨批次续号必须看 ERP 现值；
   APS 自己不保存这个序号，每次下发前查一次，已有批次沿用原号，新批次从现有最大值往后排。
2. APS 与 ERP 双向核对要拿这些行比对（见 mes_verify）。
查不到时调用方降级为本次导出顺序编号并告警，不能让序号问题挡住派工。
"""
import httpx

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


def renumber(rows, existing):
    """就地写 GONXUHAOS：IDKEY 已在 ERP 的行沿用原号，新行按 rows 顺序从该订单产品现有最大值往后排。
    existing 为 None（ERP 读不到）时按 rows 顺序从 1 起编。导出与重试下发共用这一条规则。"""
    counters = {}
    for row in rows:
        idkey = str(row.get('IDKEY') or '').strip().upper()
        key = (str(row.get('ORDERNO') or '').strip().upper(),
               str(row.get('ITEMNO') or '').strip().upper())
        known = (existing or {}).get(key) or {}
        reused = known.get('by_idkey', {}).get(idkey)
        if reused is not None:
            row['GONXUHAOS'] = str(int(reused))
            continue
        counters[key] = counters.get(key, 0) + 1
        row['GONXUHAOS'] = str(int(known.get('max') or 0) + counters[key])
    return rows
