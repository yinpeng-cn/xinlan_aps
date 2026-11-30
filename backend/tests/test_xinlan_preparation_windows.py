import asyncio
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS

import pytest

from app.plugin.module_xinlan.schedule.preparation_windows import (
    dye_changeover_minutes, preparation_rules, preparation_windows,
)
from app.plugin.module_xinlan.schedule.backward import place_backward
from app.plugin.module_xinlan.schedule.service import ScheduleService
from app.api.v1.module_system.params.schema import ParamsCreateSchema, ParamsUpdateSchema

START = datetime(2026, 12, 8, 8, tzinfo=timezone.utc)
END = START + timedelta(hours=6)


def dye(batch=1, task=10, **changes):
    return dict(batch_id=batch, task_id=task, start_at=START, end_at=END,
                operation_code='OP-102', **changes)


def test_published_leads_finish_before_dye_and_json_roundtrip():
    rules = preparation_rules({'schedule': {'warping_lead_days': 2, 'yarn_prep_lead_days': 1}})
    row = preparation_windows([dye()], rules)[0]
    assert datetime.fromisoformat(row['warping_start_at']) == START-timedelta(days=2)
    assert datetime.fromisoformat(row['warping_end_at']) == START
    assert datetime.fromisoformat(row['preparation_start_at']) == START-timedelta(days=3)
    assert row['preparation_end_at'] == row['warping_start_at']
    assert row['yarn_latest_at'] == row['preparation_start_at']
    assert row['execution_status'] is None
    assert json.loads(json.dumps(row)) == row


def test_zero_leads_share_dye_start_boundary():
    row = preparation_windows([dye()], preparation_rules({'schedule': {
        'yarn_prep_lead_days': 0, 'warping_lead_days': 0}}))[0]
    assert row['preparation_start_at'] == row['warping_start_at'] == START.isoformat()
    assert row['preparation_end_at'] == START.isoformat()
    assert row['warping_end_at'] == START.isoformat()


def test_dye_gap_defaults_to_150_until_published():
    draft = {'settingsPayload': {'resource': {'dye_changeover_minutes': 30}}}
    assert dye_changeover_minutes({'draft': draft}) == 150
    assert dye_changeover_minutes({'resource': {'dye_changeover_minutes': 60}, 'draft': draft}) == 60
    assert dye_changeover_minutes({'published': {'resource': {'dye_changeover_minutes': 0}}, 'draft': draft}) == 0


@pytest.mark.parametrize('value', [-1, 0.5, True, None, ''])
def test_setting_rejects_invalid_dye_gap_in_draft_and_published(value):
    payload = {'resource': {'dye_changeover_minutes': value}}
    for document in ({'draft': {'settingsPayload': payload}}, {'published': payload}):
        with pytest.raises(ValueError, match="染线换装间隔"):
            ParamsUpdateSchema(config_name='规则', config_key='xinlan_operational_rules',
                               config_value=json.dumps(document))


def test_draft_cannot_affect_published_and_nested_legacy_draft_is_safe():
    doc = {'published': {'schedule': {'yarn_prep_lead_days': 3}, 'draft': {}},
           'draft': {'settingsPayload': {'schedule': {'yarn_prep_lead_days': 8}}}}
    assert preparation_rules(doc)['yarn_prep_lead_days'] == 3
    assert preparation_rules(doc['published'])['yarn_prep_lead_days'] == 3
    assert preparation_rules({'draft': doc['draft']})['yarn_prep_lead_days'] == 1


@pytest.mark.parametrize('value', [-1, 16, 'NaN', 'Infinity', None, True, 'wrong'])
def test_invalid_values_rejected(value):
    with pytest.raises(ValueError):
        preparation_rules({'schedule': {'warping_lead_days': value}})


def test_merged_and_split_tasks_keep_member_batch_identity():
    rows = [dye(), dye(), dye(batch=2), dye(task=11)]
    rows.append({**dye(task=12), 'operation_code':'OP-107'})
    windows = preparation_windows(rows, preparation_rules({}))
    assert [(w['batch_id'], w['dye_task_id']) for w in windows] == [(1,10),(2,10),(1,11)]
    assert all(w['warping_end_at'] == START.isoformat() for w in windows)


@pytest.mark.parametrize('schema', [ParamsCreateSchema, ParamsUpdateSchema])
def test_setting_api_schema_roundtrip_and_validation(schema):
    data = dict(config_name='rules', config_key='xinlan_operational_rules',
                config_value=json.dumps({'published': {'schedule': {'warping_lead_days':0}}}))
    assert json.loads(schema(**data).model_dump()['config_value'])['published']['schedule']['warping_lead_days'] == 0
    data['config_value'] = json.dumps({'draft': {'settingsPayload': {'schedule': {'warping_lead_days': -1}}}})
    with pytest.raises(ValueError):
        schema(**data)


def test_backward_respects_step_bounds_and_failure_does_not_move_tasks():
    task = NS(id=1, task_no='one', machine_id=1, sequence_no=1,
              process_operation_id=5, start_at=START, end_at=END)
    batch = {1:dict(route_id=1, due_at=START+timedelta(days=5),
                   material_ready_at=START, earliest_by_step={5:START+timedelta(days=2)})}
    result = place_backward([task],[(task,1,1000)],batch,{5:NS(operation_id=1)},[],START,
        lambda mid, peers:[(START,START+timedelta(days=10))],lambda b,o:0)
    assert result[0]['strategy'] == 'BACKWARD'
    assert task.start_at >= batch[1]['earliest_by_step'][5]
    old = task.start_at,task.end_at
    batch[1]['earliest_by_step'][5] = START+timedelta(days=20)
    result = place_backward([task],[(task,1,1000)],batch,{5:NS(operation_id=1)},[],START,
        lambda mid, peers:[(START,START+timedelta(days=10))],lambda b,o:0)
    assert result[0]['strategy'] == 'FAILED'
    assert (task.start_at,task.end_at) == old


def test_candidate_context_uses_published_leads_and_keeps_source_material_date():
    rows = [dict(id=1,route_id=8,operation_id=1,operation_code='OP-106',seq_no=1,
                 standard_minutes=60,duration_mode='FIXED',min_transfer_minutes=0),
            dict(id=2,route_id=8,operation_id=2,operation_code='OP-102',seq_no=2,
                 standard_minutes=60,duration_mode='FIXED',min_transfer_minutes=0)]
    class Result:
        def mappings(self): return self
        def all(self): return rows
    class Session:
        async def execute(self, query, params): return Result()
    batch = dict(id=1,route_id=8,quantity=4000,material_ready_at=START)
    asyncio.run(ScheduleService._preparation_context(Session(),'1',[batch],
        preparation_rules({'schedule':{'yarn_prep_lead_days':2,'warping_lead_days':3}}),START))
    assert batch['earliest_by_step'][2] == START+timedelta(days=5)
    assert batch['material_ready_at'] == START
    assert batch['_logical_leads'][2] == 60
    asyncio.run(ScheduleService._preparation_context(Session(),'1',[batch],
        preparation_rules({'schedule':{'yarn_prep_lead_days':0,'warping_lead_days':0}}),START))
    assert batch['earliest_by_step'][2] == START+timedelta(minutes=60)



def test_cp_sat_cannot_ignore_the_preparation_earliest_step():
    from decimal import Decimal
    from app.plugin.module_xinlan.schedule.service import cp_model
    if cp_model is None:
        pytest.skip('OR-Tools not installed')
    machine = NS(id=1,machine_code='DYE-01',priority_no=1,machine_type='DYEING', actual_capacity=4800)
    operation = NS(id=10,operation_id=100,seq_no=1,standard_qty=Decimal('100'),
        setup_minutes=0,changeover_minutes=0,standard_minutes=30,min_transfer_minutes=0,
        resource_type='DYEING',quantity_unit='M')
    batch = dict(id=1,route_id=7,product_id=3,quantity=Decimal('100'),material_ready_at=START,
        earliest_by_step={10:START+timedelta(days=3)})
    mapping = NS(product_id=3,operation_id=100,resource_type='DYEING',resource_code='DYE-01',
        mapping_type='ALLOWED',status='ACTIVE')
    result=ScheduleService._solve_cp_sat([batch],{7:[operation]},[machine],[mapping],[],[],[],START)
    assert result is not None
    assert result[(1,10)][1] >= batch['earliest_by_step'][10]


def test_shared_dye_respects_other_members_distinct_route_step_id():
    task = NS(id=1,task_no='shared',machine_id=1,sequence_no=1,process_operation_id=5,
              start_at=START,end_at=END)
    batches={1:dict(route_id=1,due_at=START+timedelta(days=5),material_ready_at=START),
             2:dict(route_id=2,due_at=START+timedelta(days=5),material_ready_at=START,
                    earliest_by_step={99:START+timedelta(days=20)},
                    earliest_by_operation={100:START+timedelta(days=20)})}
    old=task.start_at,task.end_at
    result=place_backward([task],[(task,1,500),(task,2,500)],batches,{5:NS(operation_id=100)},[],START,
        lambda mid,peers:[(START,START+timedelta(days=10))],lambda b,o:0)
    assert result[0]['strategy']=='FAILED'
    assert (task.start_at,task.end_at)==old


@pytest.mark.parametrize('document', [[], False, '', {'schedule': []}, {'schedule': None},
    {'published': []}, {'published': {'schedule': []}}])
def test_malformed_rule_sections_do_not_silently_default(document):
    with pytest.raises(ValueError):
        preparation_rules(document)


@pytest.mark.parametrize('move_dye', [False, True])
def test_adjustment_preserves_confirmed_rules_even_after_publish(monkeypatch, move_dye):
    from unittest.mock import AsyncMock
    import app.plugin.module_xinlan.schedule.service as module
    saved = preparation_windows([dye()], preparation_rules({}))
    other = preparation_windows([dye(batch=2, task=12)], preparation_rules({}))[0]
    plan = NS(status='CONFIRMED', summary={'preparation_windows': saved + [other], 'keep': 42})
    shift = timedelta(hours=2) if move_dye else timedelta(0)
    current = preparation_windows([{**dye(), 'start_at': START+shift, 'end_at': END+shift}],
                                  preparation_rules({}))
    class Result:
        def scalars(self): return self
        def all(self): return []
    class Session:
        async def execute(self, *args): return Result()
    published = AsyncMock(side_effect=AssertionError('adjustment must not adopt current published rules'))
    monkeypatch.setattr(module, 'get_json_param', published)
    monkeypatch.setattr(ScheduleService, '_get_plan', AsyncMock(return_value=plan))
    monkeypatch.setattr(ScheduleService, '_preparation_snapshot', AsyncMock(return_value=current))
    asyncio.run(ScheduleService._refresh_preparation_after_adjustment(
        Session(), '1', [NS(id=10 if move_dye else 20, plan_id=100, batch_id=1)]))
    affected = next(w for w in plan.summary['preparation_windows'] if w['batch_id'] == 1)
    assert affected['rules'] == saved[0]['rules']
    assert datetime.fromisoformat(affected['preparation_start_at']) == START+shift-timedelta(days=2)
    assert other in plan.summary['preparation_windows'] and plan.summary['keep'] == 42
    published.assert_not_awaited()


def test_weaving_guard_retains_full_720_minute_physical_route():
    batch = dict(product_id=1, route_id=8, _logical_leads={30:720})
    operation = NS(id=30,min_transfer_minutes=120)
    machine = NS(machine_type='WEAVING')
    assert ScheduleService._weaving_handover_minutes(batch, operation, [machine], {(1,8):480}) == 720


@pytest.mark.parametrize('schema', [ParamsCreateSchema, ParamsUpdateSchema])
@pytest.mark.parametrize('document', [{'published': {'schedule': []}}, {'draft': []},
    {'draft': {'settingsPayload': []}}, {'draft': {'settingsPayload': {'schedule': None}}}])
def test_settings_api_rejects_malformed_published_and_draft_sections(schema, document):
    with pytest.raises(ValueError):
        schema(config_name='rules', config_key='xinlan_operational_rules', config_value=json.dumps(document))


def test_adjustment_does_not_invent_windows_for_legacy_plan(monkeypatch):
    from unittest.mock import AsyncMock
    plan = NS(status='CONFIRMED', summary={'keep':42})
    class Result:
        def scalars(self): return self
        def all(self): return []
    class Session:
        async def execute(self, *args): return Result()
    monkeypatch.setattr(ScheduleService, '_get_plan', AsyncMock(return_value=plan))
    monkeypatch.setattr(ScheduleService, '_preparation_snapshot', AsyncMock(
        return_value=preparation_windows([dye()], preparation_rules({}))))
    asyncio.run(ScheduleService._refresh_preparation_after_adjustment(
        Session(), '1', [NS(id=20, plan_id=100, batch_id=1)]))
    assert plan.summary == {'keep':42, 'preparation_windows':[]}
