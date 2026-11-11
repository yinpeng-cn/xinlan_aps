from app.plugin.module_xinlan.schedule import mes_verify
from app.plugin.module_xinlan.schedule.mes_export import erp_idkey
from app.plugin.module_xinlan.schedule.mes_numbering import NumberingUnavailable, numbering

TENANT = '1'
ORDER = 'ORDER-01'
ITEM = 'P-1'


def row(batch='PB-1', stage='片染工序', seq='3', order=ORDER, item=ITEM):
    return {'IDKEY': erp_idkey(TENANT, batch, stage), 'GONGDANDTLID': batch,
            'ORDERNO': order, 'ITEMNO': item, 'GONGXUNAME': stage, 'GONXUHAOS': seq,
            'MEMO': 'APS'}


def erp(target, **overrides):
    data = {k: target[k] for k in ('IDKEY', 'ORDERNO', 'ITEMNO', 'GONGXUNAME', 'GONXUHAOS', 'MEMO')}
    data['ORDERID'] = '2'
    data.update(overrides)
    return data


def candidate(batch):
    return {erp_idkey(TENANT, batch, stage): batch
            for stage in ('织造工序', '片染工序', '束染工序')}


def test_empty_erp_means_every_row_is_created():
    rows = [row('PB-1'), row('PB-2', seq='4')]
    report = mes_verify.compare(rows, [], {})
    assert [c['batch_no'] for c in report['create']] == ['PB-1', 'PB-2']
    assert report['skipped'] == report['conflicts'] == report['orphans'] == report['stale'] == []


def test_same_idkey_same_order_product_is_skipped_not_resent():
    target = row()
    report = mes_verify.compare([target], [erp(target)], {})
    assert report['create'] == [] and report['conflicts'] == []
    assert [u['batch_no'] for u in report['skipped']] == ['PB-1']
    assert report['skipped'][0]['changed'] == []


def test_same_idkey_on_another_order_product_blocks_the_batch():
    target = row()
    report = mes_verify.compare([target], [erp(target, ITEMNO='P-OTHER')], {})
    assert report['create'] == [] and report['skipped'] == []
    assert [(c['batch_no'], c['fields']) for c in report['conflicts']] == [('PB-1', ['ITEMNO'])]
    assert any('已阻断' in w for w in mes_verify.warnings(report))


def test_erp_aps_row_of_another_aps_batch_is_not_an_orphan():
    other = row('PB-9', seq='1')
    report = mes_verify.compare([row('PB-1')], [erp(other)], candidate('PB-9'))
    assert report['other_aps'] == 1
    assert report['orphans'] == report['stale'] == []


def test_erp_old_stage_row_of_the_same_batch_is_stale():
    old = row(stage='织造工序', seq='2')
    report = mes_verify.compare([row('PB-1')], [erp(old)], candidate('PB-1'))
    assert [s['batch_no'] for s in report['stale']] == ['PB-1']
    assert report['orphans'] == []


def test_erp_aps_row_without_any_aps_batch_is_an_orphan():
    gone = row('PB-GONE', seq='7')
    report = mes_verify.compare([row('PB-1')], [erp(gone)], {})
    assert len(report['orphans']) == 1
    assert report['orphans'][0]['ORDERNO'] == ORDER and report['orphans'][0]['GONXUHAOS'] == '7'
    assert any('需人工清理' in w for w in mes_verify.warnings(report))


def test_leftover_row_without_aps_memo_is_still_detected_by_idkey():
    # 11-06 那批旧行没有 MEMO='APS'，但 IDKEY 是我们算出来的，照样要当残留行报出来。
    old = row(stage='织造工序', seq='2')
    report = mes_verify.compare([row('PB-1')], [erp(old, MEMO=None)], candidate('PB-1'))
    assert [(s['batch_no'], s['GONGXUNAME']) for s in report['stale']] == [('PB-1', '织造工序')]
    assert report['factory_rows'] == 0 and report['orphans'] == []


def test_skipped_row_with_different_content_is_reported_for_manual_fix():
    target = row()
    report = mes_verify.compare([target], [erp(target, JIHUALIANG=9000)], {})
    assert [s['batch_no'] for s in report['skipped']] == ['PB-1']
    assert report['skipped'][0]['changed'] == ['JIHUALIANG']
    assert any('请工厂在ERP手改' in w for w in mes_verify.warnings(report))


def test_factory_native_rows_are_counted_not_flagged():
    native = dict(erp(row(), MEMO=''), IDKEY='NATIVE-1')
    report = mes_verify.compare([row('PB-1')], [native], {})
    assert report['factory_rows'] == 1
    assert report['orphans'] == report['stale'] == report['conflicts'] == []


def test_readback_requires_every_row_and_the_same_sequence():
    rows = [row('PB-1'), row('PB-2', seq='4')]
    ok = mes_verify.confirm(rows, [erp(rows[0]), erp(rows[1])])
    assert ok == {'ok': True, 'checked': 2, 'missing': [], 'mismatch': []}
    missing = mes_verify.confirm(rows, [erp(rows[0])])
    assert [m['batch_no'] for m in missing['missing']] == ['PB-2']
    assert not missing['ok']
    wrong = mes_verify.confirm(rows, [erp(rows[0]), erp(rows[1], GONXUHAOS=9)])
    assert not wrong['ok'] and wrong['mismatch'][0]['fields'] == ['GONXUHAOS']


def test_retry_export_csv_keeps_gongdandtlid_blank_like_dispatch():
    import csv
    import io

    from app.plugin.module_xinlan.schedule.mes_dispatch import csv_content

    content = csv_content([{'row': dict(row('PB-1'), GONGDANDTLID='PB-1')}])
    parsed = list(csv.DictReader(io.StringIO(content.lstrip(chr(0xFEFF)))))
    # 重试导出的文件与正式下发同一口径：批次归属只靠 IDKEY，不把内部批次号写进工厂列。
    assert parsed[0]['GONGDANDTLID'] == ''
    assert parsed[0]['IDKEY'] == erp_idkey(TENANT, 'PB-1', '片染工序')


def test_numbering_reads_max_and_known_idkeys_and_ignores_blank_values():
    target = row('PB-1', seq='2')
    data = numbering([erp(target), erp(row('PB-2', seq='5')), erp(row('PB-3'), GONXUHAOS='')])
    state = data[(ORDER, ITEM)]
    assert state['max'] == 5
    assert state['by_idkey'][target['IDKEY']] == 2


def fake_send(monkeypatch, rows, erp_rows, post_rows):
    import asyncio

    from app.plugin.module_xinlan.schedule import mes_numbering, mes_send, mes_verify

    marks, pushes, reserved = [], [], []

    async def fake_export(session, tenant_id, batch_nos, preview, operator_id, **kwargs):
        return {'rows': rows, 'revisions': {r['GONGDANDTLID']: 1 for r in rows},
                'dispatch_records': [{'id': f"DSP-{r['GONGDANDTLID']}", 'batchNo': r['GONGDANDTLID']} for r in rows],
                'erp_rows': erp_rows, 'warnings': []}

    async def fake_push(packet):
        pushes.append(packet['batch_no'])
        return {'ok': True, 'message': '已写入'}

    async def fake_mark(session, tenant_id, dispatch_no, status, row_ids):
        marks.append((dispatch_no, status))

    async def no_known(session, tenant_id, pairs):
        return set()

    async def fake_reserve(session, tenant_id, target, dispatch_no=None):
        reserved.extend(r['IDKEY'] for r in target)

    async def fake_read(tenant_id, keys):
        if post_rows is None:
            raise NumberingUnavailable(msg='模拟ERP读不到')
        return post_rows

    monkeypatch.setattr(mes_send, 'export_mes_csv', fake_export)
    monkeypatch.setattr(mes_send, '_endpoint', lambda: ('http://node/hooks/aps-mes-dispatch', 'tok'))
    monkeypatch.setattr(mes_send, '_push', fake_push)
    monkeypatch.setattr(mes_send, '_mark', fake_mark)
    monkeypatch.setattr(mes_verify, 'known_batches', no_known)
    monkeypatch.setattr(mes_numbering, 'fetch_rows', fake_read)
    monkeypatch.setattr(mes_numbering, 'reserve', fake_reserve)
    result = asyncio.run(mes_send.send_mes(None, TENANT, [r['GONGDANDTLID'] for r in rows]))
    return result, pushes, marks, reserved


def test_dispatch_blocks_batch_whose_idkey_belongs_to_another_order_product(monkeypatch):
    rows = [row('PB-1'), row('PB-2', seq='4')]
    result, pushes, marks, reserved = fake_send(monkeypatch, rows, [erp(dict(rows[1], ITEMNO='P-OTHER'))],
                                      [erp(rows[0])])
    assert pushes == ['PB-1']
    assert ('DSP-PB-2', 'FAILED') in marks and ('DSP-PB-1', 'SENT') in marks
    assert not result['ok'] and result['failures'][0]['batch_no'] == 'PB-2'
    assert '不是同一订单产品' in result['failures'][0]['message']
    assert 'ERP双向校验' in result['message']
    assert result['verification']['post']['ok']
    assert reserved  # 冲突批次不占台账，下发的行才落台账


def test_existing_erp_row_is_never_pushed_again(monkeypatch):
    rows = [row('PB-1'), row('PB-2', seq='4')]
    # PB-1 那行 ERP 已有：只推 PB-2，PB-1 归入 already_in_erp，且它的现号要落台账备查。
    result, pushes, marks, reserved = fake_send(monkeypatch, rows, [erp(rows[0])], [erp(rows[1])])
    assert pushes == ['PB-2'] and marks == [('DSP-PB-2', 'SENT')]
    assert result['ok'] and result['sent'] == 1
    assert [item['batch_no'] for item in result['already_in_erp']] == ['PB-1']
    assert rows[0]['IDKEY'] in reserved and rows[1]['IDKEY'] in reserved
    assert '未重复下发' in result['message']


def test_dispatch_still_runs_when_erp_read_is_unavailable(monkeypatch):
    rows = [row('PB-1')]
    result, pushes, marks, reserved = fake_send(monkeypatch, rows, None, None)
    assert pushes == ['PB-1'] and result['ok'] and marks == [('DSP-PB-1', 'SENT')]
    assert result['verification'] == {'pre': None, 'post': None}
    assert '未做双向核对' in result['message']


def test_dispatch_readback_mismatch_marks_the_batch_failed(monkeypatch):
    rows = [row('PB-1')]
    result, pushes, marks, reserved = fake_send(monkeypatch, rows, [], [erp(rows[0], GONXUHAOS=99)])
    assert pushes == ['PB-1']
    assert ('DSP-PB-1', 'FAILED') in marks and not result['ok']
    assert result['failures'][0]['message'] == 'ERP回读与下发不一致，已标失败可重试'
    assert '回读' in result['message']


def test_dispatch_readback_failure_only_warns_and_keeps_sent(monkeypatch):
    rows = [row('PB-1')]
    result, pushes, marks, reserved = fake_send(monkeypatch, rows, [], None)
    assert result['ok'] and marks == [('DSP-PB-1', 'SENT')]
    assert any('请人工核对排产表' in w for w in result['warnings'])
    assert '请人工核对排产表' in result['message']
