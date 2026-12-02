from datetime import date, datetime, timezone, timedelta
from decimal import Decimal

from app.plugin.module_xinlan.order_progress.service import (
    _attach_yarn_state, _merge_by_order, _sum_metrics, _to_output, _task_progress,
)


def row(**kw):
    value = dict(sales_order_id=1, sales_order_line_id=1, order_no='TEST',
        production_order_id=1, production_order_no='MO', product_name='cloth',
        customer_name='customer', due_date=date(2027, 1, 1), line_qty=5000,
        batch_qty=5000, batch_count=2, task_count=2, completed_task_count=0,
        completed_qty=500, dye_qty=3000, weave_qty=500, material_shortage_qty=0,
        material_received_qty=0, updated_at=None, actual_report_count=1)
    return {**value, **kw}


def test_split_example_and_six_cards():
    result = _to_output(row())
    assert result['dye'] == 60
    assert result['weave'] == 10
    assert result['progress'] == 35
    assert result['stage'] == '织造'
    assert [s['stage'] for s in result['stages']] == ['采购', '领纱', '印染', '织造', '检验', '出货']


def test_denominator_does_not_grow_with_production_splits():
    rows = [row(batch_qty=2000, dye_qty=0, weave_qty=0),
            row(production_order_id=2, batch_qty=3000)]
    head, group = _merge_by_order(rows)[0]
    result = _to_output(head, _sum_metrics(group))
    assert result['qty'] == 5000
    assert result['progress'] == 35


def test_stage_quantities_cannot_exceed_order_and_no_cross_stage_sum():
    result = _to_output(row(dye_qty=5000, weave_qty=0, completed_qty=5000))
    assert result['progress'] == 50
    assert _to_output(row(dye_qty=9000, weave_qty=6000))['progress'] == 100


def test_yarn_readiness_requires_every_batch_and_reuses_resource_flags():
    data = row(all_batches=[dict(batch_id=1, batch_no='B1', quantity=2000),
                            dict(batch_id=2, batch_no='B2', quantity=3000)],
               batches=[dict(batch_id=1, dye_task_ids=[11]), dict(batch_id=2, dye_task_ids=[12])])
    resources = {11: dict(totals=dict(requirement_known=True, has_shortage=False))}
    _attach_yarn_state(data, resources, {12: 'missing'})
    assert data['yarn_material_state'] == '待核验'
    assert data['batches'][0]['material'] == '已齐套'
    data['batches'][0]['dye_task_ids'] = [11]
    data['batches'][1]['dye_task_ids'] = [12]
    resources[12] = dict(totals=dict(requirement_known=True, has_shortage=True))
    _attach_yarn_state(data, resources, {})
    assert data['yarn_material_state'] == '缺料'


NOW = datetime(2026, 10, 29, 3, tzinfo=timezone.utc)


def timed_row(shortage=False):
    batches = []
    resources = {}
    for batch_id, quantity in [(1, 3000), (2, 1000)]:
        tasks = [dict(task_id=batch_id*10+i, kind=kind, status='SCHEDULED',
            plan_status='CONFIRMED', has_report=False,
            start_at=(NOW-timedelta(days=2)).isoformat(),
            end_at=(NOW-timedelta(days=1)).isoformat()) for i, kind in [(1,'dye'),(2,'weave')]]
        batches.append(dict(batch_id=batch_id, batch_no=f'B{batch_id}', quantity=quantity,
                            dye_task_ids=[batch_id*10+1], tasks=tasks))
        resources[batch_id*10+1] = dict(totals=dict(requirement_known=True,
            has_shortage=shortage and batch_id==2, shortage_qty=10 if shortage and batch_id==2 else 0))
    data = row(line_qty=5280, production_order_qty=5280, batch_qty=4000,
        dye_qty=0, weave_qty=0, completed_qty=0, actual_weave_qty=0,
        actual_report_count=0, scheduled_task_count=4,
        all_batches=[dict(batch_id=b['batch_id'],batch_no=b['batch_no'],quantity=b['quantity']) for b in batches], batches=batches)
    _attach_yarn_state(data, resources, {}, now=NOW)
    head, group = _merge_by_order([data])[0]
    return data, _to_output(head, _sum_metrics(group))


def test_elapsed_formal_tasks_estimate_without_reports_and_keep_unbatched_quantity():
    data, result = timed_row()
    assert data['dye_qty'] == data['weave_qty'] == 4000
    assert result['progress'] == Decimal('75.76')
    assert result['progress_state'] == 'ESTIMATED'
    assert result['progress_text'] == '75.76%'
    assert result['stage'] == '织造完成'
    assert result['status'] == '已排产'


def test_short_yarn_batch_contributes_zero_for_both_stages():
    data, result = timed_row(shortage=True)
    assert data['batches'][1]['dye_qty'] == data['batches'][1]['weave_qty'] == 0
    assert data['batches'][1]['stage'] == '缺纱待补'
    assert result['progress'] == Decimal('56.82')
    assert result['material'] == '缺料'


def test_time_interpolation_boundaries_trial_and_report_override():
    task = dict(status='SCHEDULED', plan_status='CONFIRMED', has_report=False,
        start_at=NOW, end_at=NOW+timedelta(hours=2))
    assert _task_progress(task, Decimal(3000), NOW-timedelta(seconds=1), True) == (0, False)
    assert _task_progress(task, Decimal(3000), NOW+timedelta(hours=1), True) == (1500, True)
    assert _task_progress(task, Decimal(3000), NOW+timedelta(hours=3), True) == (3000, True)
    assert _task_progress({**task, 'plan_status':'TRIAL'}, Decimal(3000), NOW+timedelta(hours=1), True) == (0, False)
    assert _task_progress(task, Decimal(3000), NOW+timedelta(hours=1), False) == (0, False)
    assert _task_progress({**task, 'has_report':True, 'good_qty':100}, Decimal(3000), NOW+timedelta(hours=3), True) == (100, False)


def test_short_yarn_zeroes_actual_reports_too():
    data = row(all_batches=[dict(batch_id=1, batch_no='B1', quantity=5000)],
        batches=[dict(batch_id=1, dye_qty=5000, weave_qty=1000, dye_task_ids=[11])])
    _attach_yarn_state(data, {11:dict(totals=dict(requirement_known=True, has_shortage=True))}, {}, now=NOW)
    assert data['dye_qty'] == data['weave_qty'] == 0
    assert _to_output(data)['progress'] == 0


def test_specific_dye_names_and_inflight_stages():
    for name in ('片染', '束染'):
        for weaving in (False, True):
            tasks = [dict(task_id=11, kind='dye', operation_name=name, status='SCHEDULED',
                plan_status='CONFIRMED', has_report=False,
                start_at=NOW-timedelta(hours=3 if weaving else 1),
                end_at=NOW-timedelta(hours=1) if weaving else NOW+timedelta(hours=1))]
            if weaving:
                tasks.append(dict(task_id=12, kind='weave', operation_name='织造', status='SCHEDULED',
                    plan_status='CONFIRMED', has_report=False,
                    start_at=NOW-timedelta(hours=1), end_at=NOW+timedelta(hours=1)))
            data = row(line_qty=5000, actual_report_count=0, order_remark='加急黑纬',
                all_batches=[dict(batch_id=1, batch_no='B1', quantity=5000)],
                batches=[dict(batch_id=1, dye_task_ids=[11], tasks=tasks)])
            _attach_yarn_state(data, {11:dict(totals=dict(requirement_known=True,has_shortage=False))}, {}, now=NOW)
            head, group = _merge_by_order([data])[0]
            result = _to_output(head, _sum_metrics(group))
            assert result['stage'] == ('织造中' if weaving else name+'中')
            assert result['stages'][2]['stage'] == '印染'
            assert result['progress'] == (75 if weaving else 25)
            assert result['order_remark'] == '加急黑纬'
            assert '（' not in result['stage'] and '（' not in result['progress_text']


def test_missing_order_remark_does_not_fall_back_to_schedule_status():
    result = _to_output(row(production_order_id=None,batch_count=0))
    assert result['order_remark'] is None
