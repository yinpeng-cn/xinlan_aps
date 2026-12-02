"""Q04 delivery verdict: no definitive dates for trial/partially formal chains."""
import asyncio
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from contextlib import ExitStack

from app.plugin.module_xinlan.readiness.service import ReadinessService


def verdict(
    formal, count=2, latest=None, promised=date(2026, 10, 29),
    planning_due=date(2026, 10, 29),
):
    result = MagicMock()
    result.mappings.return_value.one.return_value = dict(
        fully_formal=formal, task_count=count, latest_end_at=latest)
    session = MagicMock()
    session.execute = AsyncMock(return_value=result)
    check = asyncio.run(ReadinessService._check_due(session, '1', dict(
        plan_id=10, batch_id=20, promised_date=promised,
        planning_due_date=planning_due)))
    return check, session


def test_trial_and_partial_confirmed_are_benign_pending_without_fixed_tardiness():
    for count in (0, 2):
        check, _ = verdict(False, count, datetime(2026, 11, 10, tzinfo=timezone.utc))
        assert check['state'] == 'ok'
        assert check['pending_formal_validation']
        assert check['evaluation_stage'] == 'pending_formal_validation'
        assert check['status'] == '交期可行性待正式排产校验'
        assert '2026' not in check['detail'] and '超期' not in check['detail']


def test_formal_date_uses_customer_timezone():
    check, _ = verdict(True, latest=datetime(2026, 10, 29, 20, tzinfo=timezone.utc))
    assert check['status'] == '超期 2 天'
    assert check['evaluation_stage'] == 'formal'
    assert not check['pending_formal_validation']


def test_formal_within_due_and_missing_due():
    latest = datetime(2026, 10, 28, 15, tzinfo=timezone.utc)
    assert verdict(True, latest=latest)[0]['state'] == 'ok'
    missing, _ = verdict(True, latest=latest, promised=date(2026, 12, 1), planning_due=None)
    assert missing['status'] == '订单无承诺交期'
    assert missing['level'] == 'soft' and missing['state'] == 'warn'


def test_production_order_due_wins_when_customer_due_is_earlier():
    check, _ = verdict(
        True,
        latest=datetime(2026, 10, 29, 20, tzinfo=timezone.utc),
        promised=date(2026, 10, 29),
        planning_due=date(2026, 11, 5),
    )
    assert check['state'] == 'ok'
    assert check['status'] == '交期 2026-11-05 内'


def test_query_gates_task_facts_and_shared_batch_membership():
    _, session = verdict(False)
    sql = str(session.execute.call_args.args[0])
    assert "sp.status = 'CONFIRMED'" in sql
    assert "st.lock_state = 'LOCKED'" in sql
    assert 'bool_and' in sql and 'xinlan_schedule_task_batch' in sql
    assert 'tb.tenant_id=st.tenant_id' in sql


def test_readiness_due_query_uses_production_order_planning_due_only():
    result = MagicMock()
    result.mappings.return_value.all.return_value = []
    session = MagicMock()
    session.execute = AsyncMock(return_value=result)
    asyncio.run(ReadinessService._load_batches(session, '1', 10))
    sql = str(session.execute.call_args.args[0])
    assert 'po.planning_due_date' in sql
    assert 'so.promised_date' not in sql
    assert 'so.promised_at' not in sql


def test_readiness_quantity_is_independent_hard_gate():
    """Even when all existing resource checks succeed, bad quantity blocks."""
    async def run():
        session = MagicMock()
        result = MagicMock()
        result.mappings.return_value.first.return_value = dict(id=1, status='TRIAL', summary={}, plan_no='P1')
        session.execute = AsyncMock(return_value=result)
        async_methods = {
            '_load_batches': [dict(batch_id=1, quantity=1000)], '_load_task_relations': {},
            '_load_param_map': {}, '_load_resource_context': {}, '_load_operation_mappings': {},
            '_dye_resources_batch': ({}, {}), '_live_weave_calendar_hint': (None, None),
        }
        checks = ['_check_tech', '_check_yarn', '_check_machine', '_check_beam', '_check_reed',
                  '_check_material_weave', '_check_machine_window', '_check_due']
        with ExitStack() as stack:
            for name, value in async_methods.items():
                stack.enter_context(patch.object(ReadinessService, name, new=AsyncMock(return_value=value)))
            for name in checks:
                stack.enter_context(patch.object(ReadinessService, name, new=AsyncMock(
                    return_value=dict(key=name, level='hard', state='ok'))))
            stack.enter_context(patch.object(ReadinessService, '_check_task', return_value=dict(key='task', level='hard', state='ok')))
            stack.enter_context(patch('app.plugin.module_xinlan.readiness.service.validate_plan_quantities',
                new=AsyncMock(return_value=[dict(batch_id=1, code='OPERATION_QUANTITY_MISMATCH', detail='织造500/1000')])) )
            report = await ReadinessService.plan_readiness(session, '1', 1)
        assert report['blocked_count'] == 1
        assert report['chains'][0]['blocked_by'] == ['quantity']
        assert report['chains'][0]['checks'][-1]['issues'][0]['code'] == 'OPERATION_QUANTITY_MISMATCH'
    asyncio.run(run())


def test_due_midnight_exactly_on_time_and_one_second_late():
    assert verdict(True,latest=datetime(2026,10,28,16,tzinfo=timezone.utc))[0]['state']=='ok'
    assert verdict(True,latest=datetime(2026,10,28,16,0,1,tzinfo=timezone.utc))[0]['status']=='超期 1 天'
    assert verdict(True,latest=datetime(2026,10,29,16,tzinfo=timezone.utc))[0]['status']=='超期 1 天'
