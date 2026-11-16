"""Readiness uses the same Q01 history keys and Q02 cycle facts as confirmation."""
import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.plugin.module_xinlan.readiness.service import ReadinessService

START = datetime(2026, 10, 30, 12, tzinfo=timezone.utc)


def fixture():
    row = dict(quantity=5000, param=dict(product_code='XF1', product_category='牛仔布', warp_code='MATERIAL-CODE',
                                       warp_specification='C32/2'))
    task = dict(task_id=1, task_no='T1', start_at=START, end_at=START + timedelta(hours=2))
    beam = dict(id=1, beam_code='B1', status='AVAILABLE', is_universal=True)
    context = dict(beams=[beam], held_reservations=[], selected=[], beam_strict_type=False)
    return row, task, context


def test_history_keys_use_category_and_warp_specification_not_model_or_material_code():
    async def run():
        row, task, context = fixture()
        context['beams'].append(dict(context['beams'][0], id=2, beam_code='B2'))
        demand = AsyncMock(return_value=dict(status='OK', qty=2, meters_per_beam=Decimal('2666.666666')))
        with patch('app.plugin.module_xinlan.schedule.service.ScheduleService._beam_demand_from_history', new=demand):
            check = await ReadinessService._check_beam(None, '1', row, task, context)
        assert check['state'] == 'ok'
        assert demand.call_args.kwargs == dict(product_category='牛仔布', yarn_spec='C32/2')
        assert len(context['selected']) == 2
    asyncio.run(run())


@pytest.mark.parametrize('status,qty', [('NO_HISTORY', 0), ('NO_BASIS', 0), ('OK', 0), ('OK', -1), ('OK', 'NaN'), ('OK', '1.5')])
def test_missing_history_or_invalid_quantity_never_defaults_to_one_even_with_held_beam(status, qty):
    async def run():
        row, task, context = fixture()
        with patch('app.plugin.module_xinlan.schedule.service.ScheduleService._beam_demand_from_history',
                   new=AsyncMock(return_value=dict(status=status, qty=qty))), \
             patch.object(ReadinessService, '_own_held_codes', return_value=['B1']), \
             patch.object(ReadinessService, '_choose_resources') as choose:
            check = await ReadinessService._check_beam(None, '1', row, task, context)
        assert check['level'] == 'hard' and check['state'] == 'bad'
        choose.assert_not_called()
        assert context['selected'] == []
    asyncio.run(run())


@pytest.mark.parametrize('facts,available', [
    # An actual delay overrides an earlier expected release.
    (dict(expected_off_machine_at=START-timedelta(hours=5), actual_off_machine_at=START+timedelta(hours=1)), False),
    (dict(expected_off_machine_at=START+timedelta(hours=5), actual_off_machine_at=START-timedelta(hours=2)), True),
    (dict(occupancy_is_outsourced=True, expected_off_machine_at=START-timedelta(hours=5), expected_return_at=START+timedelta(hours=2)), False),
    (dict(occupancy_is_outsourced=True, expected_return_at=START+timedelta(hours=2), actual_return_at=START-timedelta(hours=2)), True),
    (dict(actual_off_machine_at=START-timedelta(hours=2), occupancy_cycle_id='NEW', actual_event_cycle_id='OLD'), False),
    (dict(actual_off_machine_at=START-timedelta(hours=5), cycle_started_at=START-timedelta(hours=1)), False),
])
def test_candidate_selection_passes_actual_return_and_current_cycle_facts(facts, available):
    _, task, context = fixture()
    context['beams'][0].update(status='OCCUPIED', **facts)
    picks = ReadinessService._choose_resources(context, task, 'BEAM', None)
    assert bool(picks) is available


def test_context_selects_all_lifecycle_columns_and_param_selects_history_keys():
    async def run():
        session = MagicMock()
        result = MagicMock()
        result.mappings.return_value.all.return_value = []
        session.execute = AsyncMock(return_value=result)
        with patch('app.plugin.module_xinlan.readiness.service.get_json_param', new=AsyncMock(return_value={} )):
            await ReadinessService._load_resource_context(session, '1')
        sql = str(session.execute.call_args_list[0].args[0])
        for column in ('actual_off_machine_at', 'expected_return_at', 'actual_return_at',
                       'occupancy_is_outsourced', 'cycle_started_at', 'occupancy_cycle_id', 'actual_event_cycle_id'):
            assert column in sql
        await ReadinessService._load_param_map(session, '1', [1])
        sql = str(session.execute.call_args.args[0])
        assert 'product.product_category' in sql and 'warp.specification AS warp_specification' in sql
    asyncio.run(run())


@pytest.mark.parametrize('category', [None, '', '  '])
def test_empty_category_delegates_to_explicit_ledger_compat_not_stale_model_key(category):
    async def run():
        row, task, context = fixture()
        row['param']['product_category'] = category
        row['product_category'] = 'STALE-ROW-CATEGORY'
        with patch('app.plugin.module_xinlan.schedule.service.ScheduleService._beam_demand_from_history',
                   new=AsyncMock(return_value=dict(status='OK', qty=1, meters_per_beam=5000,
                        compatibility_fallback=True,warning='LEDGER_COMPATIBILITY',basis_level='LEDGER_MEAN'))) as demand:
            check = await ReadinessService._check_beam(None, '1', row, task, context)
        assert check['state'] == 'ok'
        assert 'LEDGER_COMPATIBILITY' in check['detail']
        assert demand.call_args.kwargs['product_category']==''
        assert demand.call_args.kwargs['yarn_spec']=='C32/2'
    asyncio.run(run())


def test_demand_shared_signature_accepts_category_keyword():
    import inspect
    from app.plugin.module_xinlan.schedule.service import ScheduleService
    parameters = inspect.signature(ScheduleService._beam_demand_from_history).parameters
    assert 'product_category' in parameters
    assert 'product_code' not in parameters


def test_existing_held_beam_cannot_hide_other_batch_overdue_occupation():
    async def run():
        row,task,context=fixture()
        task['batch_id']=17
        context['beams'][0].update(status='MOUNTING',current_batch_id=50,
            expected_off_machine_at=datetime.now(timezone.utc)-timedelta(days=6))
        with patch('app.plugin.module_xinlan.schedule.service.ScheduleService._beam_demand_from_history',
                   new=AsyncMock(return_value=dict(status='OK',qty=1,meters_per_beam=5000))), \
             patch.object(ReadinessService,'_own_held_codes',return_value=['B1']):
            check=await ReadinessService._check_beam(None,'1',row,task,context)
        assert check['state']=='bad' and 'B1' in check['detail']
    asyncio.run(run())


def test_empty_beam_precedes_preferred_forecast_release_and_conflicts_still_filter():
    _,task,context=fixture()
    task['start_at']=datetime.now(timezone.utc)+timedelta(days=20)
    task['end_at']=task['start_at']+timedelta(hours=1)
    context['beams']=[dict(id=1,beam_code='PREFERRED-BUSY',status='OCCUPIED',is_universal=True,
                          expected_off_machine_at=datetime.now(timezone.utc)+timedelta(days=2)),
                      dict(id=2,beam_code='EMPTY',status='AVAILABLE',is_universal=True)]
    assert ReadinessService._choose_resources(context,task,'BEAM','PREFERRED-BUSY')==[(2,'EMPTY')]
    context['held_reservations']=[dict(resource_type='BEAM',resource_code='EMPTY',task_id=99,
        reserved_from=task['start_at'],reserved_to=task['end_at'])]
    assert ReadinessService._choose_resources(context,task,'BEAM','PREFERRED-BUSY')==[(1,'PREFERRED-BUSY')]


def test_empty_beam_type_prefers_one_available_type_that_covers_quantity():
    _, task, context = fixture()
    context['beams'] = [
        dict(id=1, beam_code='A1', beam_type='必佳乐', status='AVAILABLE', is_universal=True),
        dict(id=2, beam_code='A2', beam_type='必佳乐', status='AVAILABLE', is_universal=True),
        dict(id=3, beam_code='B1', beam_type='丰田', status='AVAILABLE', is_universal=True),
    ]
    assert ReadinessService._choose_resources(
        context, task, 'BEAM', None, 2, required_beam_type=None
    ) == [(1, 'A1'), (2, 'A2')]


def test_explicit_beam_type_is_a_hard_filter_even_when_machine_strict_check_is_off():
    _, task, context = fixture()
    context['beam_strict_type'] = False
    context['beams'] = [
        dict(id=1, beam_code='A1', beam_type='必佳乐', status='AVAILABLE', is_universal=True),
        dict(id=2, beam_code='B1', beam_type='丰田', status='AVAILABLE', is_universal=True),
    ]
    assert ReadinessService._choose_resources(
        context, task, 'BEAM', None, 1, required_beam_type='丰田'
    ) == [(2, 'B1')]


def test_technology_card_machine_model_is_a_preference():
    _, task, context = fixture()
    task.update(machine_code='151', machine_model='必佳乐')
    context['beams'] = [
        dict(id=1, beam_code='GOOD', beam_type='必佳乐', status='AVAILABLE', is_universal=True),
        dict(id=2, beam_code='OTHER', beam_type='必佳乐', status='AVAILABLE', is_universal=True),
    ]
    assert ReadinessService._choose_resources(
        context, task, 'BEAM', None, 1, preferred_machine_model='必佳乐'
    ) == [(1, 'GOOD')]
    task['machine_model'] = '丰田'
    assert ReadinessService._choose_resources(
        context, task, 'BEAM', None, 1, preferred_machine_model='必佳乐'
    ) == [(1, 'GOOD')]
