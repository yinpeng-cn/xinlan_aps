"""Read execution evidence from existing snapshots; never turn AVAILABLE into a running fact."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from app.utils.system_param_util import get_param_value, as_int

UTC = timezone.utc
LOCAL = timezone(timedelta(hours=8))
TABLES = (
    'stg_raw_x_zhizaozhizhougongyika',
    'stg_raw_x_craft_pianranplan', 'stg_raw_x_craft_pianranplandetail',
    'stg_raw_x_craft_shuranplan', 'stg_raw_x_craft_shuranplandetail',
)


def stamp(value):
    if not value:
        return None
    try:
        result = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return (result.replace(tzinfo=LOCAL) if result.tzinfo is None else result).astimezone(UTC)
    except (ValueError, TypeError):
        return None


def event(code, source, key, state, start, finish, observed, *, release=None, extra_state=None):
    """Preserve source contradictions. End before start must never release a machine."""
    begin, end = stamp(start), stamp(finish)
    active = state in {'已上机', '上机', '束染上机', '束染生产', '分经上机', '浆纱上机', '生产中', 'RUNNING', 'STARTED'}
    done = state in {'已了机', '了机', '已完成', '已束染', '束染结束', '已分经', '已浆染', 'COMPLETED', 'FINISHED', 'OFF_MACHINE'}
    reason = None
    if (start and not begin) or (finish and not end):
        reason = '执行时间格式无效'
    elif begin and end and end < begin:
        reason = '实际结束早于实际开始'
    elif active and end:
        reason = '源状态仍在生产，但已有实际结束时间'
    elif active and not begin:
        reason = '源状态在生产，但缺少实际上机时间'
    elif done and not end:
        reason = '源状态已完成，但缺少实际结束时间'
    elif extra_state in {'制卡', '未上机'} and active:
        reason = '工艺卡状态与生产状态冲突'
    elif not active and not done and (begin or end):
        reason = '未生产状态却已有实际生产时间'
    return dict(machine_code=str(code or '').strip(), source=source, source_id=str(key or ''),
        source_status=state, state='CONFLICT' if reason else 'RUNNING' if active else 'IDLE' if done else 'PLANNED',
        reason=reason, started_at=begin, finished_at=end, observed_at=stamp(observed),
        expected_release_at=stamp(release), fact_at=end or begin)


def resolve(events, now, max_age_hours=24):
    """Only explicit recent evidence can establish running/idle; missing evidence is unknown."""
    evidence = [e for e in events if e['state'] != 'PLANNED']
    result = dict(state='UNKNOWN', reason='未收到可核实的设备执行状态', expected_release_at=None,
                  observed_at=None, source=None, evidence=events[-20:])
    if not evidence:
        return result
    # A newer MES observation supersedes the imported Oracle snapshot, preserving it in evidence.
    mes = [e for e in evidence if e['source'] == 'MES任务回执']
    oracle = [e for e in evidence if e['source'] != 'MES任务回执']
    if mes and all(e['observed_at'] for e in mes) and all(
            not e['observed_at'] or e['observed_at'] <= min(m['observed_at'] for m in mes) for e in oracle):
        evidence = mes
    latest = max(evidence, key=lambda e: e['fact_at'] or datetime.min.replace(tzinfo=UTC))
    result.update(source=latest['source'], observed_at=latest['observed_at'])
    conflicts = [e for e in evidence if e['state'] == 'CONFLICT' or
                 any(t and t > now for t in (e['started_at'], e['finished_at']))]
    if conflicts:
        result.update(state='CONFLICT', reason=conflicts[0]['reason'] or '实际执行时间晚于当前时间')
        return result
    # Fail closed on a failed/stale snapshot, including unchanged records from incremental extraction.
    if any(not e['observed_at'] or e['observed_at'] > now or now-e['observed_at'] > timedelta(hours=max_age_hours)
           for e in evidence):
        result.update(state='STALE', reason='执行快照过期或最近抽取失败，需同步核实')
        return result
    running = [e for e in evidence if e['state'] == 'RUNNING']
    if len(running) > 1:
        result.update(state='CONFLICT', reason='同一设备存在多条未结束的执行记录，需核对机位或重复占用')
    elif running:
        item = running[0]
        estimate = item['expected_release_at']
        result.update(state='RUNNING', reason='第三方记录确认生产中', source=item['source'],
            observed_at=item['observed_at'],
            expected_release_at=estimate if estimate and estimate > now else None)
    else:
        result.update(state='IDLE', reason='最近执行记录确认已结束', source=latest['source'])
    return result


def oracle_events(rows, health):
    output = []
    headers = {}
    for table in ('stg_raw_x_craft_pianranplan', 'stg_raw_x_craft_shuranplan'):
        for row in rows.get(table, []):
            headers[(table, str(row.get('planid') or '').strip())] = row
            state = row.get('planstatus')
            if table.endswith('pianranplan') and row.get('finishstatus') == '已完成':
                state = '已完成'
            detail_table = table.replace('plan', 'plandetail')
            linked = [d for d in rows.get(detail_table, [])
                      if str(d.get('waijid') or '').strip() == str(row.get('planid') or '').strip()]
            # Header and detail are the same task, not two independent running jobs.
            # Only replace header with detail when the main dyeing stage actually has times.
            if table.endswith('shuranplan') and any(d.get('shuranshijian') or d.get('shuranjieshu') for d in linked):
                continue
            output.append(event(row.get('jitai'), table, row.get('planid'), state,
                row.get('shuranshijian'), row.get('finishtime'), health.get(table)))
    for row in rows.get('stg_raw_x_zhizaozhizhougongyika', []):
        output.append(event(row.get('zhijihao'), 'stg_raw_x_zhizaozhizhougongyika', row.get('id'),
            row.get('status'), row.get('shangzhoushijian'), row.get('liaojishijian'),
            health.get('stg_raw_x_zhizaozhizhougongyika'), extra_state=row.get('shengchanzhuangtai')))
    for row in rows.get('stg_raw_x_craft_shuranplandetail', []):
        parent = headers.get(('stg_raw_x_craft_shuranplan', str(row.get('waijid') or '').strip()), {})
        state = row.get('status')
        # Only the matching process stage may describe the current machine. Finished upstream
        # stages retain their own end timestamps and do not assert the downstream machine is free.
        stages = [('jitai', 'shuranshijian', 'shuranjieshu', {'束染上机', '束染生产'}, {'已束染', '已分经', '分经上机', '浆纱上机', '已浆染'}),
                  ('fenjingjitai', 'fenjingriji', 'fenjingjieshu', {'分经上机'}, {'已分经', '浆纱上机', '已浆染'}),
                  ('jrjitai', 'jrshangjishijian', 'jrjieshushijian', {'浆纱上机'}, {'已浆染'})]
        for code, begin, end, active, done in stages:
            if state not in active | done and not (row.get(begin) or row.get(end)):
                continue
            output.append(event(row.get(code) or parent.get(code), 'stg_raw_x_craft_shuranplandetail',
                str(row.get('idkey')) + ':' + code, '生产中' if state in active else '已完成' if state in done else state,
                row.get(begin), row.get(end), health.get('stg_raw_x_craft_shuranplandetail')))
    return output


async def load_execution(session, tenant_id, machines, now):
    groups = defaultdict(list)
    warnings = []
    age = max(1, min(168, as_int(await get_param_value('xinlan_machine_execution_max_age_hours', session, default='24'), 24)))
    # Raw snapshots are the single-factory tenant-1 feed. Never leak them to other tenants.
    if str(tenant_id) == '1':
        names = ['stg.'+t for t in TABLES] + ['stg.etl_log']
        exists = (await session.execute(text('SELECT to_regclass(n) IS NOT NULL FROM unnest(CAST(:names AS text[])) n'), {'names':names})).scalars().all()
        rows, health = {}, {}
        if exists[-1]:
            logs = (await session.execute(text("""SELECT DISTINCT ON (table_name) table_name,status,finished_at
                FROM stg.etl_log WHERE lower(stage)='extract' AND table_name=ANY(CAST(:tables AS text[]))
                ORDER BY table_name,id DESC"""), {'tables':list(TABLES)})).mappings().all()
            health = {r['table_name']: r['finished_at'] if r['status'] == 'SUCCESS' else None for r in logs}
        for name, available in zip(TABLES, exists):
            if available:
                rows[name] = (await session.execute(text('SELECT to_jsonb(r) FROM stg.'+name+' r'))).scalars().all()
        identities = defaultdict(list)
        for m in machines:
            identities[m.machine_code.strip()].append(m.id)
        for item in oracle_events(rows, health):
            ids = identities.get(item['machine_code'], [])
            if len(ids) == 1:
                groups[ids[0]].append(item)
            else:
                warnings.append(dict(source=item['source'],source_id=item['source_id'],
                    machine_code=item['machine_code'],reason='机台标识缺失、未映射或跨车间重号，未推断设备状态'))
    # Canonical MES feedback fields are optional on older installations; JSON projection is schema compatible.
    feedback = (await session.execute(text("""SELECT to_jsonb(t) FROM public.xinlan_schedule_task t
        WHERE t.tenant_id=:tenant AND t.machine_id IS NOT NULL
          AND (to_jsonb(t)->>'execution_started_at' IS NOT NULL
            OR to_jsonb(t)->>'execution_completed_at' IS NOT NULL
            OR to_jsonb(t)->>'actual_off_machine_at' IS NOT NULL)"""), {'tenant':tenant_id})).scalars().all()
    for row in feedback:
        finish = row.get('actual_off_machine_at') or row.get('execution_completed_at')
        groups[row['machine_id']].append(event(str(row['machine_id']), 'MES任务回执', row['id'],
            'COMPLETED' if finish else 'RUNNING', row.get('execution_started_at'), finish,
            row.get('updated_time'), release=row.get('end_at')))
    return {m.id: resolve(groups[m.id], now, age) for m in machines}, warnings
