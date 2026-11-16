from datetime import datetime, timedelta, timezone
from app.plugin.module_xinlan.schedule.machine_execution import event, resolve, oracle_events

NOW = datetime(2026, 11, 3, 4, tzinfo=timezone.utc)

def evidence(state='RUNNING', start=None, finish=None, observed=NOW, source='Oracle', key='1', release=None):
    return event('P1', source, key, state, start, finish, observed, release=release)

def test_missing_and_stale_never_release_machine():
    assert resolve([], NOW)['state'] == 'UNKNOWN'
    for observed in (None, NOW-timedelta(days=2), NOW+timedelta(seconds=1)):
        e = evidence(start=NOW-timedelta(hours=2), observed=observed)
        assert resolve([e], NOW)['state'] == 'STALE'

def test_running_requires_actual_start_and_release_is_only_an_estimate():
    assert resolve([evidence()], NOW)['state'] == 'CONFLICT'
    e = evidence(start=NOW-timedelta(hours=2), release=NOW+timedelta(hours=1))
    assert resolve([e], NOW)['expected_release_at'] == NOW+timedelta(hours=1)
    assert resolve([evidence(start=NOW-timedelta(hours=2))], NOW)['expected_release_at'] is None

def test_contradictory_and_future_execution_do_not_release_machine():
    start = NOW-timedelta(hours=2)
    assert resolve([evidence(start=start, finish=NOW)], NOW)['state'] == 'CONFLICT'
    assert resolve([evidence('COMPLETED', start, start-timedelta(hours=1))], NOW)['state'] == 'CONFLICT'
    assert resolve([evidence(start=NOW+timedelta(hours=1))], NOW)['state'] == 'CONFLICT'
    assert resolve([evidence('COMPLETED', start, NOW)], NOW)['state'] == 'IDLE'

def test_multiple_unfinished_jobs_need_machine_position_verification():
    a=evidence(start=NOW-timedelta(hours=2))
    b=evidence(start=NOW-timedelta(hours=1), key='2')
    assert resolve([a,b], NOW)['state'] == 'CONFLICT'

def test_newer_mes_supersedes_snapshot_but_not_newer_oracle_conflict():
    oracle=evidence(start=NOW-timedelta(days=2), observed=NOW-timedelta(days=1))
    mes=evidence('COMPLETED', NOW-timedelta(hours=3), NOW-timedelta(hours=1), source='MES任务回执')
    assert resolve([oracle,mes], NOW)['state'] == 'IDLE'
    oracle=evidence(start=None, observed=NOW+timedelta(minutes=1))
    assert resolve([oracle,mes], NOW)['state'] == 'CONFLICT'

def test_stage_mapping_uses_parent_planid_without_warping_machine_guess():
    header='stg_raw_x_craft_shuranplan'
    detail='stg_raw_x_craft_shuranplandetail'
    rows={header:[dict(planid='PLAN1',jitai='S1',jrjitai='J1',planstatus='束染上机')],
          detail:[dict(idkey='D1',waijid='PLAN1',status='束染上机',shuranshijian=NOW-timedelta(hours=1))],
          'stg_raw_x_craft_pianranplandetail':[dict(drillcrew='Z2',status='已上机')]}
    events=oracle_events(rows,{header:NOW,detail:NOW})
    assert len(events)==1
    assert events[0]['machine_code']=='S1'
    assert resolve(events,NOW)['state']=='RUNNING'

def test_loom_card_conflict_is_preserved():
    e=event('3030','loom','card','已上机',NOW-timedelta(hours=1),None,NOW,extra_state='制卡')
    assert resolve([e],NOW)['state']=='CONFLICT'

def test_snapshot_records_only_map_unique_codes_and_skip_empty_evidence():
    import json
    from app.plugin.module_xinlan.schedule.machine_execution import build_snapshot_records
    header='stg_raw_x_craft_shuranplan'
    detail='stg_raw_x_craft_shuranplandetail'
    rows={header:[dict(planid='PLAN1',jitai='S1',jrjitai='J1',planstatus='束染上机')],
          detail:[dict(idkey='D1',waijid='PLAN1',status='束染上机',shuranshijian=NOW-timedelta(hours=1))],
          'stg_raw_x_zhizaozhizhougongyika':[dict(id='B1',zhijihao='P1',status='已上机',
              shangzhoushijian=NOW-timedelta(hours=1),shengchanzhuangtai='生产')]}
    records,warnings=build_snapshot_records([(1,'P1'),(2,'P1'),(3,'S1')],rows,{header:NOW,detail:NOW},[],NOW,24)
    assert records[3]['state']=='RUNNING'
    assert records[1]['state']=='UNKNOWN' and records[1]['evidence']==[]
    assert warnings
    json.dumps(records[3]['evidence'])
