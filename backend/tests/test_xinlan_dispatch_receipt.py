from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from app.plugin.module_xinlan.schedule.dispatch_receipt import validate_batch


START = datetime(2026, 10, 24, tzinfo=timezone.utc)


def fixture():
    task = dict(task_id=10, plan_id=1, plan_status='CONFIRMED', task_status='SCHEDULED',
                lock_state='LOCKED', start_at=START, end_at=START+timedelta(hours=2),
                machine_code='3030', operation_name='织造', beam_demand_qty=2,
                beam_codes=['B1', 'B2'], reed_specification='5.9-240', reed_required_qty=2,
                material_codes=['Y1', 'Y2'])
    resources = [('MACHINE', '3030'), ('BEAM', 'B1'), ('BEAM', 'B2'),
                 ('COMB', '5.9-240'), ('MATERIAL', 'Y1'), ('MATERIAL', 'Y2')]
    reservations = [dict(id=i+1, task_id=10, resource_type=kind, resource_code=code,
                         resource_specification=None, reserved_qty=2 if kind == 'COMB' else 1,
                         status='HELD', reserved_from=START, reserved_to=task['end_at'])
                    for i, (kind, code) in enumerate(resources)]
    return task, reservations


def test_database_facts_recover_receipt_without_browser_cache():
    task, reservations = fixture()
    result = validate_batch('PB-1', [task], reservations)
    assert result['ready']
    assert result['receipt']['source'] == 'database'
    assert len(result['receipt']['reservations']) == 6
    assert 'receiptNo' not in result['receipt']


@pytest.mark.parametrize('failure', ['trial', 'unlocked', 'running', 'released',
                                     'window', 'reed_qty', 'reed_spec', 'material',
                                     'beam', 'machine', 'missing_beam_requirement'])
def test_real_missing_or_stale_reservations_still_block(failure):
    task, reservations = deepcopy(fixture())
    if failure == 'trial': task['plan_status'] = 'TRIAL'
    elif failure == 'unlocked': task['lock_state'] = 'UNLOCKED'
    elif failure == 'running': task['task_status'] = 'RUNNING'
    elif failure == 'released': reservations[1]['status'] = 'RELEASED'
    elif failure == 'window': reservations[0]['reserved_to'] -= timedelta(minutes=1)
    elif failure == 'reed_qty': reservations[3]['reserved_qty'] = 1
    elif failure == 'reed_spec': reservations[3]['resource_code'] = '5.9-205'
    elif failure == 'material': reservations.pop()
    elif failure == 'beam': reservations[1]['resource_code'] = 'WRONG_BEAM'
    elif failure == 'machine': reservations[0]['resource_code'] = 'OTHER_MACHINE'
    elif failure == 'missing_beam_requirement': task['beam_demand_qty'] = 0
    result = validate_batch('PB-1', [task], reservations)
    assert not result['ready']
    assert result['receipt'] is None
    assert result['issues']


def test_missing_batch_does_not_return_a_receipt():
    assert not validate_batch('NO-SUCH-BATCH', [], [])['ready']
