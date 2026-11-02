"""Normalize legacy finishing-plan identifiers without rebuilding production chains.

Defaults to rollback. --apply commits only numbering/source metadata and current
plan-summary references. Immutable historical change audits are left intact.
"""
import argparse
import asyncio
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import asyncpg
from app.config.setting import settings


def replace_batch_refs(value, mapping):
    if isinstance(value, list):
        return [replace_batch_refs(v, mapping) for v in value]
    if isinstance(value, dict):
        return {k: mapping.get(v, v) if k in {'batch_no', 'batchNo', 'no'} and isinstance(v, str)
                else replace_batch_refs(v, mapping) for k, v in value.items()}
    return value


async def main(apply=False):
    conn = await asyncpg.connect(host=settings.DATABASE_HOST, port=settings.DATABASE_PORT,
        database=settings.DATABASE_NAME, user=settings.DATABASE_USER,
        password=settings.DATABASE_PASSWORD, timeout=10)
    tx = conn.transaction()
    await tx.start()
    try:
        await conn.execute("SET LOCAL lock_timeout='5s'")
        await conn.execute('LOCK TABLE xinlan_production_batch IN SHARE ROW EXCLUSIVE MODE')
        await conn.execute('LOCK TABLE xinlan_schedule_plan IN SHARE ROW EXCLUSIVE MODE')
        rows = await conn.fetch('''SELECT b.*,po.production_order_no
            FROM xinlan_production_batch b JOIN xinlan_production_order po
              ON po.id=b.production_order_id AND po.tenant_id=b.tenant_id
            ORDER BY b.tenant_id,b.production_order_id,b.id''')
        original = {r['id']: dict(r) for r in rows}
        existing = {(r['tenant_id'], r['batch_no']) for r in rows}
        seq = {}
        for r in rows:
            prefix = f"PB-{r['production_order_no']}-P"
            if r['batch_no'].startswith(prefix) and (m := re.search(r'-P(\d+)$', r['batch_no'])):
                key = (r['tenant_id'], r['production_order_id'])
                seq[key] = max(seq.get(key, 0), int(m[1]))
        renames = []
        for r in rows:
            if not re.fullmatch(r'ZL\d+', r['batch_no']):
                continue
            key = (r['tenant_id'], r['production_order_id'])
            while True:
                seq[key] = seq.get(key, 0) + 1
                new = f"PB-{r['production_order_no']}-P{seq[key]:02d}"
                assert len(new) <= 64
                if (r['tenant_id'], new) not in existing:
                    existing.add((r['tenant_id'], new)); break
            assert not r['source_plan_no'] or r['source_plan_no'] == r['batch_no'], 'Conflicting source metadata'
            renames.append({'id': r['id'], 'tenant_id': r['tenant_id'], 'old': r['batch_no'], 'new': new})
        summaries = await conn.fetch('SELECT id,tenant_id,summary FROM xinlan_schedule_plan')
        before_refs = await conn.fetch('SELECT task_id,batch_id FROM xinlan_schedule_task_batch ORDER BY task_id,batch_id')
        before_tasks = await conn.fetch('SELECT id,batch_id FROM xinlan_schedule_task ORDER BY id')
        audit_before = await conn.fetch('SELECT id,before_json,after_json FROM xinlan_schedule_change_audit ORDER BY id')
        for r in renames:
            await conn.execute('''UPDATE xinlan_production_batch SET batch_no=$1,
                source_plan_no=coalesce(nullif(source_plan_no,''),$2),version=version+1,
                updated_time=now() WHERE id=$3''', r['new'],r['old'],r['id'])
        changed_summaries = []
        for r in summaries:
            mapping = {x['old']:x['new'] for x in renames if x['tenant_id']==r['tenant_id']}
            old = json.loads(r['summary']) if isinstance(r['summary'],str) else r['summary']
            new = replace_batch_refs(old,mapping)
            if new != old:
                changed_summaries.append({'id':r['id'],'summary':old})
                await conn.execute('UPDATE xinlan_schedule_plan SET summary=$1::jsonb,version=version+1,updated_time=now() WHERE id=$2',json.dumps(new,ensure_ascii=False),r['id'])
        after = {r['id']:dict(r) for r in await conn.fetch('SELECT * FROM xinlan_production_batch')}
        assert len(after)==len(rows)
        for r in rows:
            for key in ('production_order_id','route_id','quantity','status','material_ready_at','selected_yarns'):
                assert after[r['id']][key]==r[key], (r['id'],key)
        assert before_refs==await conn.fetch('SELECT task_id,batch_id FROM xinlan_schedule_task_batch ORDER BY task_id,batch_id')
        assert before_tasks==await conn.fetch('SELECT id,batch_id FROM xinlan_schedule_task ORDER BY id')
        assert audit_before==await conn.fetch('SELECT id,before_json,after_json FROM xinlan_schedule_change_audit ORDER BY id')
        if apply:
            backup = Path(__file__).resolve().parents[3]/'tmp/batch_number_review_20261102/batch_number_backup.json'
            assert not backup.exists(), 'Backup already exists; review before another apply'
            backup.parent.mkdir(parents=True,exist_ok=True)
            backup.write_text(json.dumps({'batches':[original[x['id']] for x in renames],
                'plan_summaries':changed_summaries,'renames':renames},ensure_ascii=False,default=str,indent=2),encoding='utf8')
            await tx.commit()
        else:
            await tx.rollback()
        print(json.dumps({'committed':apply,'renamed':len(renames),'summaries_updated':len(changed_summaries),
            'batch_ids_quantities_statuses_task_links_audits_unchanged':True,'mapping':renames},ensure_ascii=False))
    except BaseException:
        if not tx._state.name in {'COMMITTED','ROLLEDBACK'}:
            await tx.rollback()
        raise
    finally:
        await conn.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--apply',action='store_true')
    asyncio.run(main(parser.parse_args().apply))
