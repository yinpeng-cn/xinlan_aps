import asyncio
import csv
import io
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.plugin.module_xinlan.schedule.mes_export import (
    COLUMNS,
    build_csv,
    fingerprint,
    validate_rows,
)

START = datetime(2026, 11, 3, tzinfo=timezone.utc)
SEQ = {'整经': 1, '片染': 2, '上机': 3, '织造': 4}


def tasks(batch='PB-1', source='D-1', product='P-1', qty=40, end_qty=40):
    common = dict(tenant_id='1', batch_no=batch, source_detail_key=source, product_code=product,
      sales_order_no='ORDER-01', plan_id=3, plan_status='CONFIRMED', plan_name='正式方案', task_status='SCHEDULED', lock_state='LOCKED',
      batch_qty=qty, cumulative_qty=end_qty, member_qty=qty, machine_code='M1', workshop_name='车间', selected_beam_type='实选轴型',
      detail=dict(idkey=source, batchno='2', orderqty='1000', jingchangamount='100', peibuamount='110',
                  orderunit='M', item_c_spec='规格,带逗号', shangjizuzhi='组织', fyproductcode='片染'))
    return [dict(common, task_id=i + 1, operation_seq=SEQ[stage], operation_name=stage,
                 start_at=START + timedelta(hours=i), end_at=START + timedelta(hours=i + 1))
            for i, stage in enumerate(['整经', '片染', '上机', '织造'])]


def test_batch_window_50_columns_no_fake_execution_and_stable_uuid():
    rows = tasks(); groups = validate_rows(rows, ['PB-1']); revisions = {'PB-1': (1, START)}
    content, exported, warnings = build_csv(groups, revisions)
    parsed = list(csv.DictReader(io.StringIO(content.lstrip('\ufeff'))))
    assert len(COLUMNS) == 50 and list(parsed[0])[-1] == 'GONGDANDTLID'
    # 一个生产批次只出一条主生产计划行，工序取路线 seq_no 最靠前的可下发工序（本样本是片染）。
    assert len(parsed) == 1 and parsed[0]['GONGXUNAME'] == '片染工序'
    assert parsed[0]['GONXUHAOS'] == '1' and parsed[0]['JIHUAZHUANGTAI'] == '未计划'
    # 工厂 STARTTIME/ENDTIME 只到日，取该行自己工序的计划日，不是整批窗口。
    assert parsed[0]['STARTTIME'] == '2026-11-03' and parsed[0]['ENDTIME'] == '2026-11-03'
    assert parsed[0]['JIHUALIANG'] == '40' and parsed[0]['PEIBUAMOUNT'] == '110'
    assert parsed[0]['MEMO'] == 'APS' and parsed[0]['BANBENHAO'] == '1'
    assert parsed[0]['GANGHAO'] == parsed[0]['CHANGDU'] == ''
    assert parsed[0]['ORDERID'] == '2' and parsed[0]['GUIGE'] == '规格,带逗号'
    assert parsed[0]['SHENGCHANJINDU'] == parsed[0]['GONGDANID'] == parsed[0]['PLANNAME'] == ''
    assert parsed[0]['GONGDANDTLID'] == ''
    # IDKEY 与生产批次映射：32 位大写十六进制，跨版本稳定，回执可按批次反查。
    assert len(parsed[0]['IDKEY']) == 32 and parsed[0]['IDKEY'] == parsed[0]['IDKEY'].upper()
    assert build_csv(groups, revisions)[0] == content
    assert build_csv(groups, {'PB-1': (2, START)})[1][0]['IDKEY'] == exported[0]['IDKEY']
    assert warnings  # source fields missing, still exportable


def test_shared_task_member_batches_preserve_order_product():
    a = tasks(qty=40, end_qty=40); b = tasks('PB-2', 'D-2', 'P-2', 60, 60)
    # A shared physical dye task is included once for each member with own quantity.
    a[1]['task_id'] = b[1]['task_id'] = 999
    content, rows, _ = build_csv(validate_rows(a + b, ['PB-1', 'PB-2']), {'PB-1': (1, START), 'PB-2': (1, START)})
    assert len(rows) == 2 and {r['ITEMNO'] for r in rows} == {'P-1', 'P-2'}
    assert len({r['IDKEY'] for r in rows}) == 2
    # GONXUHAOS 按订单产品各自计数：不同产品都从 1 开始。
    assert [r['GONXUHAOS'] for r in rows] == ['1', '1']


def test_gongxuhaos_follows_dispatch_order_per_order_product():
    a = tasks('PB-A1'); b = tasks('PB-B3'); c = tasks('PB-A2'); d = tasks('PB-B2'); e = tasks('PB-B1')
    order = ['PB-A1', 'PB-B3', 'PB-A2', 'PB-B2', 'PB-B1']
    revisions = dict.fromkeys(order, (1, START))
    _, rows, _ = build_csv(validate_rows(a + b + c + d + e, order), revisions)
    # 同一订单产品按本次下发顺序数 1..N；导出只算不存，ERP 侧仍按 IDKEY 定位批次。
    assert [(r['GONGDANDTLID'], r['GONXUHAOS']) for r in rows] == [
        ('PB-A1', '1'), ('PB-B3', '2'), ('PB-A2', '3'), ('PB-B2', '4'), ('PB-B1', '5')]


@pytest.mark.parametrize('bad', ['missing_header', 'unlocked', 'duplicate', 'quantity', 'two_plans'])
def test_invalid_identity_or_formal_schedule_blocks_export(bad):
    rows = tasks()
    if bad == 'missing_header': rows[0]['detail'] = None
    if bad == 'unlocked': rows[0]['lock_state'] = 'UNLOCKED'
    if bad == 'duplicate': rows.append(rows[0])
    if bad == 'quantity': rows[1]['member_qty'] = 1
    if bad == 'two_plans': rows[0]['plan_id'] = 9
    with pytest.raises(ValueError): validate_rows(rows, ['PB-1'])


def test_planned_qty_is_each_member_batch_quantity_not_detail_order_qty():
    a = tasks(qty=40, end_qty=40); b = tasks('PB-2', qty=60, end_qty=100)
    _, rows, _ = build_csv(validate_rows(a + b, ['PB-1', 'PB-2']), {'PB-1': (1, START), 'PB-2': (1, START)})
    assert len(rows) == 2
    assert {r['JIHUALIANG'] for r in rows if r['GONGDANDTLID'] == 'PB-1'} == {'40'}
    assert {r['JIHUALIANG'] for r in rows if r['GONGDANDTLID'] == 'PB-2'} == {'60'}
    assert {r['PEIBUAMOUNT'] for r in rows} == {'110'}


def test_raw_quantities_do_not_require_positive_production_denominator():
    rows = tasks()
    for t in rows: t['detail']['jingchangamount'] = '0'
    _, exported, _ = build_csv(validate_rows(rows, ['PB-1']), {'PB-1': (1, START)})
    assert all(r['JIHUALIANG'] == '40' and r['PEIBUAMOUNT'] == '110' for r in exported)


def test_extraction_counters_do_not_create_a_new_csv_revision():
    a = tasks(); b = tasks()
    for t in a: t['detail'].update(etl_ts='old', etl_batch_id=1)
    for t in b: t['detail'].update(etl_ts='new', etl_batch_id=2)
    assert fingerprint(a) == fingerprint(b)
    for t in b: t['detail']['orderqty'] = '1001'
    assert fingerprint(a) != fingerprint(b)


def test_selected_beam_models_repeat_across_stages_without_crossing_batches():
    a = tasks(); b = tasks('PB-2', 'D-2', 'P-2')
    for task in a + b: task['selected_beam_type'] = None
    a[-1]['selected_beam_type'] = '必佳乐新、必佳乐旧'
    a[0]['selected_beam_type'] = '必佳乐新'
    b[-1]['selected_beam_type'] = '丰田'
    _, exported, _ = build_csv(validate_rows(a + b, ['PB-1', 'PB-2']), {'PB-1': (1, START), 'PB-2': (1, START)})
    assert {r['ZHOULEI'] for r in exported if r['GONGDANDTLID'] == 'PB-1'} == {'必佳乐新、必佳乐旧'}
    assert {r['ZHOULEI'] for r in exported if r['GONGDANDTLID'] == 'PB-2'} == {'丰田'}
    assert {r['GONGXUNAME'] for r in exported} == {'片染工序'}


def test_item_code_uses_detail_lurubianma():
    rows = tasks()
    for task in rows:
        task['detail']['lurubianma'] = 'LURU-G'
    _, exported, _ = build_csv(validate_rows(rows, ['PB-1']), {'PB-1': (1, START)})
    assert {r['ITEMBIANHAO'] for r in exported} == {'LURU-G'}


def test_item_code_has_no_fallback_when_lurubianma_is_missing():
    rows = tasks()
    _, exported, warnings = build_csv(validate_rows(rows, ['PB-1']), {'PB-1': (1, START)})
    assert {r['ITEMBIANHAO'] for r in exported} == {''}
    assert any('ITEMBIANHAO' in w for w in warnings)


def test_missing_selected_beam_stays_empty_instead_of_using_order_requirement():
    rows = tasks()
    for task in rows:
        task['selected_beam_type'] = None
        task['detail']['zhizhou'] = '订单要求，尚未选择实际织轴'
    _, exported, warnings = build_csv(validate_rows(rows, ['PB-1']), {'PB-1': (1, START)})
    assert all(r['ZHOULEI'] == '' for r in exported)
    assert any('ZHOULEI' in warning for warning in warnings)


def test_export_rule_change_requires_new_revision(monkeypatch):
    from app.plugin.module_xinlan.schedule import mes_export
    previous = fingerprint(tasks())
    monkeypatch.setattr(mes_export, 'CSV_RULE_VERSION', 'different-approved-rule')
    assert fingerprint(tasks()) != previous


def test_single_unplanned_row_keeps_weaving_unit_and_empty_ganghao_changdu():
    rows = tasks()
    for task in rows:
        task['workshop_name'] = '染色二车间'
    rows[-1]['workshop_name'] = '织造三车间'
    _, exported, _ = build_csv(validate_rows(rows, ['PB-1']), {'PB-1': (1, START)})
    assert [r['GONGXUNAME'] for r in exported] == ['片染工序']
    assert [r['JIHUAZHUANGTAI'] for r in exported] == ['未计划']
    # 工厂 ZHIZAOJIAGONGHU 只写织造单位名，不带「织造」前缀；GANGHAO/CHANGDU 本系统不填。
    assert all(r['ZHIZAOJIAGONGHU'] == '三车间' and r['CHANGDU'] == r['GANGHAO'] == '' for r in exported)
    assert exported[0]['CHEJIAN'] == '染色二车间'
    rows[1]['operation_name'] = '束染'
    _, exported, _ = build_csv(validate_rows(rows, ['PB-1']), {'PB-1': (1, START)})
    assert exported[0]['GONGXUNAME'] == '束染工序' and exported[0]['JIHUAZHUANGTAI'] == '未计划'


def test_factory_workshop_unit_name_and_dispatch_order_sequence():
    a = tasks(); b = tasks('PB-2', 'D-2', 'P-1', 60, 60)
    a[-1]['workshop_name'] = '织造二分厂(未来工厂)'; b[-1]['workshop_name'] = '织造二分厂(未来工厂)'
    _, exported, _ = build_csv(validate_rows(a + b, ['PB-1', 'PB-2']), {'PB-1': (1, START), 'PB-2': (1, START)})
    assert {r['ZHIZAOJIAGONGHU'] for r in exported} == {'二分厂(未来工厂)'}
    # 同一订单产品的两个批次按本次下发顺序编 1、2。
    assert [r['GONXUHAOS'] for r in exported] == ['1', '2']


def test_dye_machine_and_workshop_are_written_on_the_single_row():
    rows = tasks()
    rows[-1]['machine_code'] = '3100'; rows[-1]['workshop_name'] = '织造二分厂'
    rows[1]['machine_code'] = 'P2'; rows[1]['workshop_name'] = '片染车间'
    rows[0]['plan_generated_at'] = datetime(2026, 11, 1, 16, 0, tzinfo=timezone.utc)
    rows[0]['detail']['peibumenfu'] = '206.0'
    _, exported, _ = build_csv(validate_rows(rows, ['PB-1']), {'PB-1': (1, START)})
    # JITAI/CHEJIAN 是浆染侧两列，取染色任务的那台机、那个车间。
    assert {r['JITAI'] for r in exported} == {'P2'}
    assert {r['CHEJIAN'] for r in exported} == {'片染车间'}
    assert all(r['PEIBUMENFU'] == '206' for r in exported)
    assert all(r['PLANTIME'] == '2026-11-02 00:00:00' for r in exported)


def test_missing_weaving_workshop_is_not_guessed():
    rows = tasks()
    rows[-1]['workshop_name'] = None
    for task in rows: task['detail']['jingchangamount'] = None
    _, exported, warnings = build_csv(validate_rows(rows, ['PB-1']), {'PB-1': (1, START)})
    assert all(r['ZHIZAOJIAGONGHU'] == r['CHANGDU'] == '' for r in exported)
    assert any('ZHIZAOJIAGONGHU' in w for w in warnings)


# GONXUHAOS 续号依据＝ERP 现值 + APS 已发序号台账，两者合成 mes_numbering.plan 的形状。
PRODUCT = ('ORDER-01', 'P-1')


def idkey_of(batch):
    return build_csv(validate_rows(tasks(batch), [batch]), {batch: (1, START)})[1][0]['IDKEY']


def state(**by_batch):
    """把「批次→ERP 现存号」折算成 plan() 入参（等价 mes_numbering.numbering 的输出）。"""
    erp = {PRODUCT: {'max': max(by_batch.values()),
                     'by_idkey': {idkey_of(batch): number for batch, number in by_batch.items()}}}
    return plan(erp)


def plan(erp=None, issued=None):
    from app.plugin.module_xinlan.schedule.mes_numbering import plan as merge_plan
    return merge_plan(erp or {}, issued)


def issued_state(pairs):
    """台账形状：pairs = [(批次, 号), ...]。"""
    return {PRODUCT: {'max': max(n for _b, n in pairs),
                      'by_idkey': {idkey_of(batch): n for batch, n in pairs}}}


def test_existing_erp_number_is_reused_for_same_idkey():
    a = tasks('PB-A1')
    existing = state(**{'PB-A1': 3})
    _, rows, _ = build_csv(validate_rows(a, ['PB-A1']), {'PB-A1': (2, START)}, existing)
    # 重发/重排不清号：ERP 里这一行本来就是 3，继续写 3。
    assert [(r['GONGDANDTLID'], r['GONXUHAOS']) for r in rows] == [('PB-A1', '3')]


def test_deleted_row_takes_back_its_original_number_from_the_ledger():
    # 用户口径：导出时 b2=1、b3=2；工厂把 b2 删了；再导 b2 仍取 1（不是 3）。
    batches = ['PB-B2', 'PB-B3']
    rows = [row for batch in batches for row in tasks(batch)]
    erp = {PRODUCT: {'max': 2, 'by_idkey': {idkey_of('PB-B3'): 2}}}
    result = build_csv(validate_rows(rows, batches), dict.fromkeys(batches, (1, START)),
                       plan(erp, issued_state([('PB-B2', 1), ('PB-B3', 2)])))[1]
    assert [(r['GONGDANDTLID'], r['GONXUHAOS']) for r in result] == [
        ('PB-B2', '1'), ('PB-B3', '2')]


def test_original_number_taken_by_another_row_shifts_forward():
    # 台账号 1 已被 ERP 里别的行占着 ⇒ 顺位到第一个空号（2 也占着 ⇒ 3）。
    batches = ['PB-B2']
    erp = {PRODUCT: {'max': 2, 'by_idkey': {'OCCUPIED1': 1, 'OCCUPIED2': 2}}}
    result = build_csv(validate_rows(tasks('PB-B2'), batches), dict.fromkeys(batches, (1, START)),
                       plan(erp, issued_state([('PB-B2', 1)])))[1]
    assert [(r['GONGDANDTLID'], r['GONXUHAOS']) for r in result] == [('PB-B2', '3')]


def test_brand_new_batch_still_continues_from_erp_max():
    batches = ['PB-NEW']
    erp = {PRODUCT: {'max': 2, 'by_idkey': {idkey_of('PB-B2'): 1, idkey_of('PB-B3'): 2}}}
    result = build_csv(validate_rows(tasks('PB-NEW'), batches), dict.fromkeys(batches, (1, START)),
                       plan(erp))[1]
    # 没有台账记录的全新批次不补历史空洞，直接接最大值。
    assert result[0]['GONXUHAOS'] == '3'


def test_new_batches_continue_from_erp_max_in_dispatch_order():
    batches = ['PB-A2', 'PB-B1', 'PB-A1']
    rows = [row for batch in batches for row in tasks(batch)]
    revisions = dict.fromkeys(batches, (1, START))
    # ERP 现有同一订单产品 b2=1、b3=2；之后再依次导入 a2、b1、a1 ⇒ 3、4、5。
    existing = state(**{'PB-B2': 1, 'PB-B3': 2})
    _, exported, _ = build_csv(validate_rows(rows, batches), revisions, existing)
    assert [(r['GONGDANDTLID'], r['GONXUHAOS']) for r in exported] == [
        ('PB-A2', '3'), ('PB-B1', '4'), ('PB-A1', '5')]


def test_known_batch_keeps_number_while_new_batch_takes_next():
    batches = ['PB-A2', 'PB-B1']
    rows = [row for batch in batches for row in tasks(batch)]
    revisions = dict.fromkeys(batches, (1, START))
    # a2 上一轮已拿到 3（ERP 现值），本轮新批次 b1 只能排到 4，不能把 a2 挤成 4。
    existing = state(**{'PB-B2': 1, 'PB-B3': 2, 'PB-A2': 3})
    _, exported, _ = build_csv(validate_rows(rows, batches), revisions, existing)
    assert [(r['GONGDANDTLID'], r['GONXUHAOS']) for r in exported] == [('PB-A2', '3'), ('PB-B1', '4')]


def test_repeated_exports_do_not_consume_erp_numbers():
    # 导出多少次都不改 ERP 现值：同一批次每次导出拿到的号相同，后续下发入库只按 ERP 续号。
    existing = state(**{'PB-B2': 1, 'PB-B3': 2})
    revisions = {'PB-A1': (1, START)}
    for _ in range(3):
        _, exported, _ = build_csv(validate_rows(tasks('PB-A1'), ['PB-A1']), revisions, existing)
        assert exported[0]['GONXUHAOS'] == '3'
    both = validate_rows(tasks('PB-A1') + tasks('PB-B1'), ['PB-A1', 'PB-B1'])
    _, exported, _ = build_csv(both, {'PB-A1': (1, START), 'PB-B1': (1, START)}, existing)
    assert [(r['GONGDANDTLID'], r['GONXUHAOS']) for r in exported] == [
        ('PB-A1', '3'), ('PB-B1', '4')]


def test_different_order_products_are_numbered_from_their_own_erp_max():
    a = tasks('PB-A1')
    b = tasks('PB-C1', 'D-2', 'P-2')
    existing = plan({PRODUCT: {'max': 7, 'by_idkey': {idkey_of('PB-X1'): 7}},
                     ('ORDER-01', 'P-2'): {'max': 2, 'by_idkey': {}}})
    _, exported, _ = build_csv(validate_rows(a + b, ['PB-A1', 'PB-C1']),
                               {'PB-A1': (1, START), 'PB-C1': (1, START)}, existing)
    assert [(r['ITEMNO'], r['GONXUHAOS']) for r in exported] == [('P-1', '8'), ('P-2', '3')]


def test_renumber_is_the_single_rule_shared_by_export_and_retry():
    from app.plugin.module_xinlan.schedule.mes_numbering import renumber

    rows = [{'IDKEY': 'K1', 'ORDERNO': 'ORDER-01', 'ITEMNO': 'P-1'},
            {'IDKEY': 'K2', 'ORDERNO': 'ORDER-01', 'ITEMNO': 'P-1'}]
    # ERP 现存 2、5；K1 的台账原号 1 还空着 ⇒ 取回 1；K2 用 ERP 现号 2。
    renumber(rows, plan({PRODUCT: {'max': 5, 'by_idkey': {'K2': 2, 'K3': 5}}},
                        {PRODUCT: {'max': 1, 'by_idkey': {'K1': 1}}}))
    assert [row['GONXUHAOS'] for row in rows] == ['1', '2']
    renumber(rows, None)
    assert [row['GONXUHAOS'] for row in rows] == ['1', '2']


def test_numbering_reads_erp_rows_through_node_red(monkeypatch):
    from app.config.setting import settings
    from app.plugin.module_xinlan.schedule import mes_numbering
    original = httpx.AsyncClient
    monkeypatch.setattr(settings, 'XINLAN_MES_GONXUHAOS_URL', 'http://node-red/hooks/aps-mes-gonxuhaos')
    monkeypatch.setattr(settings, 'XINLAN_MES_HOOK_TOKEN', 'test-mes-secret')
    seen = {}

    def handler(req):
        seen['key'] = req.headers['x-aps-mes-key']
        seen['body'] = json.loads(req.read())
        return httpx.Response(200, json={'ok': True, 'rows': [
            {'ORDERNO': 'order-01', 'ITEMNO': 'p-1', 'IDKEY': 'B2KEY', 'GONXUHAOS': '1'},
            {'ORDERNO': 'ORDER-01', 'ITEMNO': 'P-1', 'IDKEY': 'B3KEY', 'GONXUHAOS': '2'},
            {'ORDERNO': 'ORDER-01', 'ITEMNO': 'P-1', 'IDKEY': 'BADKEY', 'GONXUHAOS': ''}]})

    monkeypatch.setattr(httpx, 'AsyncClient',
                        lambda **kw: original(**kw, transport=httpx.MockTransport(handler)))
    result = asyncio.run(mes_numbering.fetch('1', [('ORDER-01', 'P-1')]))
    assert seen['key'] == 'test-mes-secret'
    assert seen['body'] == {'tenant_id': '1', 'keys': [{'order_no': 'ORDER-01', 'item_no': 'P-1'}]}
    assert result == {('ORDER-01', 'P-1'): {'max': 2, 'by_idkey': {'B2KEY': 1, 'B3KEY': 2}}}


def test_numbering_derives_endpoint_from_dispatch_hook(monkeypatch):
    from app.config.setting import settings
    from app.plugin.module_xinlan.schedule import mes_numbering
    monkeypatch.setattr(settings, 'XINLAN_MES_GONXUHAOS_URL', '')
    monkeypatch.setattr(settings, 'XINLAN_MES_HOOK_URL', 'http://node-red/hooks/aps-mes-dispatch')
    monkeypatch.setattr(settings, 'XINLAN_MES_HOOK_TOKEN', 'test-mes-secret')
    assert mes_numbering._endpoint() == ('http://node-red/hooks/aps-mes-gonxuhaos', 'test-mes-secret')


def test_numbering_unavailable_when_not_configured(monkeypatch):
    from app.config.setting import settings
    from app.plugin.module_xinlan.schedule import mes_numbering
    for name in ('XINLAN_MES_GONXUHAOS_URL', 'XINLAN_MES_HOOK_URL', 'XINLAN_SYNC_HOOK_URL'):
        monkeypatch.setattr(settings, name, '')
    with pytest.raises(mes_numbering.NumberingUnavailable):
        asyncio.run(mes_numbering.fetch('1', [('ORDER-01', 'P-1')]))
