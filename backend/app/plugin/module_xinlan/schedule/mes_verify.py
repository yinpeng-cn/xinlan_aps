"""APS 与 ERP 排产表双向核对。

方向一（APS→ERP）：本次要下发的每个批次，其 IDKEY 在 ERP 里要么不存在（新增），
要么就是同一订单产品的那一行（更新）；IDKEY 落在别的订单产品上时必须拦住，
否则 MERGE 会把别的订单的行改写成本批次。
方向二（ERP→APS）：ERP 里 IDKEY 能由「租户+批次+工序」算回来的行就是 APS 写的（MEMO 只作辅助，
早期下发的行没有 MEMO='APS'）。对不回任何现有批次的是孤儿行（批次已删除/改名），
对得上批次但不是该批次当前工序的是旧口径残留行。

判定只比身份与序号（IDKEY/ORDERNO/ITEMNO/GONXUHAOS），数量与时间本来就会随重排变化。
"""
from sqlalchemy import text

from .mes_export import STAGES, erp_idkey


def norm(value):
    return str(value if value is not None else '').strip().upper()


def aps_rows(tenant_id, groups):
    """只做核对用的 APS 侧期望行，不生成 CSV、不落任何记录。"""
    from .mes_export import first_stage, quantity_text

    rows = []
    for no, tasks in groups.items():
        base = tasks[0]
        _stage, stage_name = first_stage(tasks)
        rows.append({'IDKEY': erp_idkey(tenant_id, no, stage_name), 'GONGDANDTLID': no,
                     'ORDERNO': base['sales_order_no'], 'ITEMNO': base['product_code'],
                     'GONGXUNAME': stage_name, 'JIHUALIANG': quantity_text(base.get('batch_qty'))})
    return rows


def candidates(tenant_id, batch_nos):
    """这些批次在 ERP 里可能出现的全部 IDKEY（三种工序各一条）。"""
    return {erp_idkey(tenant_id, no, stage): no for no in batch_nos for stage in STAGES.values()}


async def known_batches(session, tenant_id, pairs):
    """这些订单产品在 APS 里现有的全部生产批次（不分方案），用于识别 ERP 孤儿行。"""
    orders, items = [], []
    for order, item in {(norm(o), norm(i)) for o, i in pairs if norm(o) and norm(i)}:
        orders.append(order)
        items.append(item)
    if not orders:
        return set()
    rows = (await session.execute(text("""
        SELECT DISTINCT b.batch_no
          FROM public.xinlan_production_batch b
          JOIN public.xinlan_production_order o
            ON o.id=b.production_order_id AND o.tenant_id=b.tenant_id
          JOIN public.xinlan_sales_order_line sol
            ON sol.id=o.sales_order_line_id AND sol.tenant_id=o.tenant_id
          JOIN public.xinlan_sales_order so
            ON so.id=sol.sales_order_id AND so.tenant_id=sol.tenant_id
          JOIN public.xinlan_product pd
            ON pd.id=sol.product_id AND pd.tenant_id=sol.tenant_id
         WHERE b.tenant_id=:t
           AND EXISTS (SELECT 1 FROM unnest(CAST(:orders AS text[]), CAST(:items AS text[])) AS k(o,p)
                        WHERE upper(trim(so.sales_order_no))=k.o
                          AND upper(trim(pd.product_code))=k.p)
        """), {'t': tenant_id, 'orders': orders, 'items': items})).scalars().all()
    return set(rows)


def compare(rows, erp_rows, candidates):
    """rows: 本次导出/下发行；erp_rows: ERP 现有行；candidates: {IDKEY: batch_no}（该订单产品所有 APS 批次×三工序）。

    工厂侧只开放查询/新增 ⇒ ERP 已有的那行不再重写，归 skipped（不是 update）；
    只有 ERP 还没有的 IDKEY 才进 create。已存在那行的工序/计划数量与本次不一致时记进
    changed，提示由工厂在 ERP 手改——APS 既不能改、也不偷偷堆第二行。
    """
    expected = {norm(r.get('IDKEY')): r for r in rows}
    dispatched = {r['GONGDANDTLID'] for r in rows}
    seen = set()
    create, skipped, conflicts = [], [], []
    stale, orphans = [], []
    other_aps = 0
    factory_rows = 0
    for erp in erp_rows:
        idkey = norm(erp.get('IDKEY'))
        memo = norm(erp.get('MEMO'))
        if idkey in expected:
            seen.add(idkey)
            row = expected[idkey]
            mismatch = [col for col in ('ORDERNO', 'ITEMNO')
                        if norm(erp.get(col)) != norm(row.get(col))]
            if mismatch:
                conflicts.append({'IDKEY': idkey, 'batch_no': row['GONGDANDTLID'],
                                  'ORDERNO': row.get('ORDERNO'), 'ITEMNO': row.get('ITEMNO'),
                                  'erp_ORDERNO': norm(erp.get('ORDERNO')),
                                  'erp_ITEMNO': norm(erp.get('ITEMNO')), 'fields': mismatch})
            else:
                skipped.append({'IDKEY': idkey, 'batch_no': row['GONGDANDTLID'],
                                'GONGXUNAME': row.get('GONGXUNAME'),
                                'GONXUHAOS': row.get('GONXUHAOS'),
                                'erp_GONXUHAOS': str(erp.get('GONXUHAOS') or '').strip(),
                                'changed': [col for col in ('GONGXUNAME', 'JIHUALIANG')
                                            if norm(erp.get(col)) != norm(row.get(col))]})
        elif idkey in candidates:
            # IDKEY 是我们按「租户|批次|工序」算出来的 uuid5，命中就足以证明是 APS 写的行，
            # 不看 MEMO（11-06 那批旧行没有 MEMO='APS'）。
            if candidates[idkey] in dispatched:
                stale.append({'IDKEY': idkey, 'batch_no': candidates[idkey],
                              'GONGXUNAME': str(erp.get('GONGXUNAME') or '').strip(),
                              'GONXUHAOS': str(erp.get('GONXUHAOS') or '').strip()})
            else:
                # 同一订单产品其它批次的行：本轮没有下发它，不算异常。
                other_aps += 1
        elif memo == 'APS':
            orphans.append({'IDKEY': idkey,
                            'ORDERNO': str(erp.get('ORDERNO') or '').strip(),
                            'ITEMNO': str(erp.get('ITEMNO') or '').strip(),
                            'GONGXUNAME': str(erp.get('GONGXUNAME') or '').strip(),
                            'GONXUHAOS': str(erp.get('GONXUHAOS') or '').strip()})
        else:
            factory_rows += 1
    for idkey, row in expected.items():
        if idkey not in seen:
            create.append({'IDKEY': idkey, 'batch_no': row['GONGDANDTLID'],
                           'GONGXUNAME': row.get('GONGXUNAME'), 'GONXUHAOS': row.get('GONXUHAOS')})
    return {'aps_rows': len(rows), 'erp_rows': len(erp_rows), 'factory_rows': factory_rows,
            'other_aps': other_aps, 'create': create, 'skipped': skipped, 'conflicts': conflicts,
            'orphans': orphans, 'stale': stale}


def confirm(rows, erp_rows):
    """下发后回读：本次每行都必须出现在 ERP，且订单/品号/序号与下发一致。"""
    actual = {norm(r.get('IDKEY')): r for r in erp_rows}
    missing, mismatch = [], []
    for row in rows:
        idkey = norm(row.get('IDKEY'))
        erp = actual.get(idkey)
        if erp is None:
            missing.append({'IDKEY': idkey, 'batch_no': row['GONGDANDTLID'],
                            'GONXUHAOS': row.get('GONXUHAOS')})
            continue
        fields = [col for col in ('ORDERNO', 'ITEMNO', 'GONXUHAOS')
                  if norm(erp.get(col)) != norm(row.get(col))]
        if fields:
            mismatch.append({'IDKEY': idkey, 'batch_no': row['GONGDANDTLID'], 'fields': fields,
                             'aps': {c: norm(row.get(c)) for c in fields},
                             'erp': {c: norm(erp.get(c)) for c in fields}})
    return {'ok': not missing and not mismatch, 'checked': len(rows),
            'missing': missing, 'mismatch': mismatch}


def summary(report, confirmed=None):
    """给页面的中文摘要：只讲数量与需人工处理的项。"""
    changed = sum(1 for item in report['skipped'] if item['changed'])
    parts = [f"ERP双向校验：本次{report['aps_rows']}行，待新增{len(report['create'])}、"
             f"ERP已存在不重发{len(report['skipped'])}、工厂原生行{report['factory_rows']}"]
    if changed:
        parts.append(f'其中{changed}行ERP内容与本次不同，需工厂在ERP手改')
    if report['conflicts']:
        parts.append(f"IDKEY冲突{len(report['conflicts'])}")
    if report['orphans']:
        parts.append(f"ERP孤儿APS行{len(report['orphans'])}")
    if report['stale']:
        parts.append(f"旧工序残留行{len(report['stale'])}")
    if confirmed is not None:
        parts.append('回读一致' if confirmed['ok'] else
                     f"回读缺{len(confirmed['missing'])}行、不一致{len(confirmed['mismatch'])}行")
    return '；'.join(parts)


def warnings(report):
    """冲突/孤儿/残留/内容不一致都只提示不阻断，但必须让人看见。"""
    out = []
    if report['conflicts']:
        first = report['conflicts'][0]
        out.append(f"ERP行{first['IDKEY']}属于{first['erp_ORDERNO']}/{first['erp_ITEMNO']}，"
                   f"与本次{first['batch_no']}不是同一订单产品，已阻断该批次")
    changed = [item for item in report['skipped'] if item['changed']]
    if changed:
        first = changed[0]
        out.append(f"ERP有{len(changed)}行已存在但内容与本次不同（如{first['batch_no']} "
                   f"{'、'.join(first['changed'])}），APS无修改权限，请工厂在ERP手改")
    if report['orphans']:
        first = report['orphans'][0]
        out.append(f"ERP有{len(report['orphans'])}行APS写入行已对不上APS批次"
                   f"（如{first['ORDERNO']}/{first['ITEMNO']} {first['GONGXUNAME']} GONXUHAOS={first['GONXUHAOS']}），需人工清理")
    if report['stale']:
        first = report['stale'][0]
        out.append(f"ERP有{len(report['stale'])}行是同一批次的旧工序残留"
                   f"（如{first['batch_no']} {first['GONGXUNAME']}），建议清理")
    return out


async def erp_state(tenant_id, rows, known_batch_nos):
    """读 ERP 现有行 + 由 APS 批次全集生成候选 IDKEY。"""
    from . import mes_numbering

    keys = list({(norm(r['ORDERNO']), norm(r['ITEMNO'])) for r in rows})
    return await mes_numbering.fetch_rows(tenant_id, keys), candidates(tenant_id, known_batch_nos)


async def verify_batches(session, tenant_id, batch_nos):
    """只读核对：不生成 CSV、不建下发记录、不写 ERP。"""
    from .mes_export import SQL, validate_rows

    rows = [dict(r, tenant_id=str(tenant_id)) for r in (await session.execute(
        text(SQL), {'tenant_id': tenant_id, 'batch_nos': list(batch_nos)})).mappings().all()]
    groups = validate_rows(rows, batch_nos)
    expected = aps_rows(tenant_id, groups)
    keys = list({(norm(r['ORDERNO']), norm(r['ITEMNO'])) for r in expected})
    erp_rows, cand = await erp_state(tenant_id, expected,
                                     await known_batches(session, tenant_id, keys))
    report = compare(expected, erp_rows, cand)
    return {'batch_nos': list(groups), 'report': report, 'summary': summary(report)}
