"""Q05 regressions; no database writes in unit tests."""
import asyncio
from copy import deepcopy
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.exceptions import CustomException
from app.plugin.module_xinlan.schedule.quantity_validation import (
    assert_plan_quantities, evaluate_quantities, validate_plan_quantities,
)


def fixture():
    return (
        dict(id=1, status='TRIAL', summary={}),
        [dict(id=1, batch_no='PB1', route_id=10, quantity='1000', status='READY')],
        [dict(id=i, route_id=10, operation_id=i, operation_code=f'OP{i}', status='ACTIVE') for i in (11, 12)],
        [dict(id=i, batch_id=1, process_operation_id=i+10, operation_id=i+10, status='PLANNED') for i in (1, 2)],
        [dict(task_id=i, batch_id=1, quantity='1000') for i in (1, 2)],
    )


def codes(data, scope=None):
    return {i['code'] for i in evaluate_quantities(*data, batch_ids=scope)}


def test_each_operation_conserves_independently_not_cross_operation_sum():
    data = fixture()
    assert not codes(data)
    data[-1][0]['quantity'] = '600'
    data[-1][1]['quantity'] = '400'
    assert codes(data) == {'OPERATION_QUANTITY_MISMATCH'}


@pytest.mark.parametrize('quantity', ['500', '1500', '2000', '0', '-1', None, 'NaN', 'Infinity'])
def test_half_double_zero_negative_or_nonfinite_rejected(quantity):
    data = fixture()
    data[-1][1]['quantity'] = quantity
    assert codes(data)


def test_same_operation_split_sum_and_decimal_precision():
    data = fixture()
    data[3].append(dict(data[3][1], id=3))
    data[4][1]['quantity'] = '600.0001'
    data[4].append(dict(task_id=3, batch_id=1, quantity='399.9999'))
    assert not codes(data)
    data[4][-1]['quantity'] = '399.9998'
    assert 'OPERATION_QUANTITY_MISMATCH' in codes(data)


def test_missing_operation_or_link_cannot_be_coalesced_to_batch_quantity():
    data = fixture()
    data[-1].pop()
    assert 'MISSING_TASK_BATCH_LINK' in codes(data)
    data[3].pop()
    assert codes(data) == {'OPERATION_QUANTITY_MISMATCH'}


def test_duplicate_and_cancelled_replaced_tasks():
    data = fixture()
    data[-1].append(dict(data[-1][1]))
    assert 'DUPLICATE_TASK_BATCH_LINK' in codes(data)
    data = fixture()
    for i, status in enumerate(('CANCELLED', 'REPLACED', 'SUPERSEDED'), start=3):
        data[3].append(dict(data[3][1], id=i, status=status))
        data[4].append(dict(task_id=i, batch_id=1, quantity='-4'))
    assert not codes(data)


def test_existing_sizing_task_on_valid_route_is_allowed_but_quantity_still_checked():
    data=fixture()
    data[2].append(dict(id=99,route_id=10,operation_id=99,operation_code='OP-108',status='ACTIVE'))
    data[3].append(dict(id=3,batch_id=1,process_operation_id=99,operation_id=99,status='SCHEDULED'))
    data[4].append(dict(task_id=3,batch_id=1,quantity='1000'))
    assert not codes(data)
    data[4][-1]['quantity']='500'
    assert codes(data)=={'OPERATION_QUANTITY_MISMATCH'}


def test_optional_legacy_task_does_not_become_required_for_other_batch_on_same_route():
    data=fixture()
    data[1].append(dict(id=2,batch_no='PB2',route_id=10,quantity='1000',status='READY'))
    for i in (1,2):
        data[3].append(dict(data[3][i-1],id=i+3,batch_id=2))
        data[4].append(dict(task_id=i+3,batch_id=2,quantity='1000'))
    data[2].append(dict(id=99,route_id=10,operation_id=99,operation_code='OP-108',status='ACTIVE'))
    data[3].append(dict(id=3,batch_id=1,process_operation_id=99,operation_id=99,status='SCHEDULED'))
    data[4].append(dict(task_id=3,batch_id=1,quantity='1000'))
    assert not codes(data)


def test_unrelated_route_or_ambiguous_legacy_operation_is_not_accepted():
    data=fixture()
    data[2].append(dict(id=99,route_id=20,operation_id=99,operation_code='OP-108',status='ACTIVE'))
    data[3].append(dict(id=3,batch_id=1,process_operation_id=99,operation_id=99,status='SCHEDULED'))
    data[4].append(dict(task_id=3,batch_id=1,quantity='1000'))
    assert codes(data)=={'INVALID_OPERATION'}
    data[2][-1]['route_id']=10
    data[2].append(dict(data[2][-1],id=98))
    data[3][-1]['process_operation_id']=97
    assert codes(data)=={'INVALID_OPERATION'}


def test_merged_shares_different_routes_and_scope_closure():
    data = fixture()
    data[1][0]['quantity'] = '2000'
    data[1].append(dict(id=2, batch_no='PB2', route_id=20, quantity='3000', status='READY'))
    data[2].extend(dict(o, id=o['id']+10, route_id=20) for o in list(data[2]))
    data[3].append(dict(id=3, batch_id=2, process_operation_id=22, operation_id=12, status='PLANNED'))
    data[4][:] = [dict(task_id=1, batch_id=1, quantity='2000'),
                  dict(task_id=1, batch_id=2, quantity='3000'),
                  dict(task_id=2, batch_id=1, quantity='2000'),
                  dict(task_id=3, batch_id=2, quantity='3000')]
    assert not codes(data, [1])
    data[4][-1]['quantity'] = '1500'
    issues = evaluate_quantities(*data, batch_ids=[1])
    assert any(i['batch_id'] == 2 and i['code'] == 'OPERATION_QUANTITY_MISMATCH' for i in issues)


def test_wrong_operation_missing_batch_and_explicit_scope():
    data = fixture()
    data[3][1]['operation_id'] = 999
    data[3][1]['process_operation_id'] = 999
    assert 'INVALID_OPERATION' in codes(data)
    assert not codes(data, [])
    assert 'INVALID_BATCH' in codes(fixture(), [999])


def test_historical_direct_fallback_is_explicit_wholly_linkless_only():
    data = fixture()
    data[-1].clear()
    assert 'MISSING_TASK_BATCH_LINK' in codes(data)
    data[0]['summary'] = {'quantity_validation': {'legacy_direct_batch_full': True}}
    assert not codes(data)
    data[3][0]['has_any_link'] = True  # Includes links from a mismatched tenant.
    assert 'MISSING_TASK_BATCH_LINK' in codes(data)
    data[3][0]['has_any_link'] = False
    data[-1].append(dict(task_id=1, batch_id=1, quantity='1000'))
    assert 'MISSING_TASK_BATCH_LINK' in codes(data)


def test_inactive_and_explicit_non_scheduled_operations_not_necessary():
    data = fixture()
    data[2].append(dict(id=99, route_id=10, operation_id=99, operation_code='OP-108', status='ACTIVE'))
    data[2].append(dict(id=98, route_id=10, operation_id=98, operation_code='OP98', status='INACTIVE'))
    assert not codes(data)


def test_missing_route_or_invalid_plan_fails_closed():
    data = fixture()
    data[2].clear()
    assert 'MISSING_REQUIRED_OPERATIONS' in codes(data)
    data[0]['status'] = 'CANCELLED'
    assert codes(data) == {'INVALID_PLAN'}


def test_assert_api_raises_structured_custom_exception_and_no_commit():
    async def run():
        session = AsyncMock()
        findings = [dict(code='OPERATION_QUANTITY_MISMATCH', detail='织造500/1000')]
        with patch('app.plugin.module_xinlan.schedule.quantity_validation.validate_plan_quantities',
                   new=AsyncMock(return_value=findings)) as validator:
            with pytest.raises(CustomException) as caught:
                await assert_plan_quantities(session, 'tenant', 1, [2])
            assert caught.value.status_code == 400
            assert caught.value.data['quantity_issues'] == findings
            validator.assert_awaited_once_with(session, 'tenant', 1, [2])
            session.commit.assert_not_awaited()
    asyncio.run(run())


def test_database_adapter_uses_scheduling_drop_boundary_not_absent_machine_heuristic():
    async def run():
        plan, batches, ops, tasks, links = fixture()
        ops.append(dict(id=99, route_id=10, operation_id=99, operation_code='OP-106', status='ACTIVE'))
        values = [plan, tasks, links, batches, ops]
        results = []
        for value in values:
            result = MagicMock()
            result.mappings.return_value.first.return_value = value
            result.mappings.return_value.all.return_value = value
            results.append(result)
        session = MagicMock()
        session.execute = AsyncMock(side_effect=results)

        async def scheduling_drop(session, tenant_id, routes):
            return {r: [op for op in group if op.id != 99] for r, group in routes.items()}

        with patch('app.plugin.module_xinlan.schedule.service.ScheduleService._drop_unscheduled_operations',
                   new=AsyncMock(side_effect=scheduling_drop)) as drop:
            assert not await validate_plan_quantities(session, '1', 1)
            drop.assert_awaited_once()
        # A missing weaving task remains a violation; no machine-based fallback.
        tasks.pop()
        assert 'OPERATION_QUANTITY_MISMATCH' in codes((plan, batches, ops[:2], tasks, links))
    asyncio.run(run())
