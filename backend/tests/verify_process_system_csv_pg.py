"""Real original-system CSV import/readback/export/reimport test; always rollback.

Run from backend with its venv. The compatible nullable-column migration must
be applied first; this verifier never changes schema or commits test rows.
"""
import asyncio
import csv
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from types import SimpleNamespace
import uuid

from fastapi import UploadFile
from sqlalchemy import text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.plugin.module_xinlan.process_route.controller import import_process_route_controller
from app.plugin.module_xinlan.process_route.csv_import import CSV_COLUMNS, csv_payload
from app.plugin.module_xinlan.process_route.service import ProcessRouteService, ProcessOperationService
from app.core.exceptions import CustomException

BASE = Path(__file__).resolve().parents[1]
FRONTEND = BASE.parent / 'frontend/public/xinlan-v3.3.21/assets/js/process-data.js'


def encode(rows):
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=CSV_COLUMNS)
    writer.writeheader()
    writer.writerows(rows)
    return ('\ufeff' + stream.getvalue()).encode('utf-8')


def frontend_export(routes, steps):
    program = r'''
const fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(process.argv[1],'utf8');
const input=JSON.parse(fs.readFileSync(0,'utf8'));
const helpers=source.slice(source.indexOf('  function csvCell('),source.indexOf('  function bind(){'));
const loader=source.slice(source.indexOf('  async function loadProcessRoutesFromBackend()'),source.indexOf('  function installBackendImportBridge()'));
const dateFormatter=source.match(/  const localDate=.*$/m)[0];
const md={state:{processRoutes:[]},registerProcessRoutes(rows){this.state.processRoutes=rows;}};
const ctx=vm.createContext({md,window:{},Promise,Map,Number,Date,localStamp:v=>v,
 authFetch:async url=>({ok:true,json:async()=>({data:url.includes('/operations')?input.steps:input.routes})})});
vm.runInContext(dateFormatter+'\n'+helpers+loader,ctx);
(async()=>{await ctx.loadProcessRoutesFromBackend();process.stdout.write(ctx.exportRows(md.state.processRoutes));})().catch(e=>{console.error(e);process.exit(1);});
'''
    return subprocess.check_output(['node', '-e', program, str(FRONTEND)],
                                   input=json.dumps({'routes': routes, 'steps': steps}, default=str),
                                   encoding='utf-8', env=dict(os.environ, TZ='Asia/Shanghai')).encode('utf-8')


async def main():
    conf = {}
    for line in (BASE / 'env/.env.dev').read_text(encoding='utf-8-sig').splitlines():
        match = re.match(r'^\s*(DATABASE_\w+)\s*=\s*["\']?([^\n\r"\'#]+)', line)
        if match:
            conf[match[1]] = match[2].strip()
    engine = create_async_engine(URL.create('postgresql+asyncpg', username=conf['DATABASE_USER'],
        password=conf['DATABASE_PASSWORD'], host=conf['DATABASE_HOST'],
        port=int(conf['DATABASE_PORT']), database=conf['DATABASE_NAME']))
    report = {'mode': 'ROLLBACK_ONLY', 'columns': list(CSV_COLUMNS)}
    marker = 'CSV-SYSTEM-CHECK-' + uuid.uuid4().hex[:12]
    async with AsyncSession(engine, expire_on_commit=False) as db:
        try:
            await db.execute(text("SET LOCAL lock_timeout='3s'"))
            await db.execute(text("SET LOCAL statement_timeout='15s'"))
            async def snapshot():
                result = {}
                for table in ('xinlan_process_route', 'xinlan_process_operation', 'xinlan_schedule_task'):
                    result[table] = list((await db.execute(text(f'''SELECT count(*),md5(coalesce(string_agg(row_to_json(t)::text,'' ORDER BY id),'')) FROM public.{table} t'''))).one())
                return result
            before = await snapshot()
            products = (await db.execute(text("SELECT id,product_code FROM public.xinlan_product WHERE tenant_id='1' AND status='ACTIVE' ORDER BY CASE WHEN product_code='XF70126CK' THEN 0 ELSE 1 END,id LIMIT 1"))).mappings().all()
            ops = (await db.execute(text("SELECT operation_code,operation_name FROM public.xinlan_operation WHERE tenant_id='1' AND status='ACTIVE' AND operation_name IN ('片染','织造') ORDER BY operation_name"))).mappings().all()
            assert products and len(ops) == 2
            rows = []
            for seq, op in enumerate(ops, 1):
                row = dict.fromkeys(CSV_COLUMNS, '')
                row.update({'路线编码': marker, '版本': 'V1', '产品': products[0]['product_code'],
                    '工序顺序': str(seq), '工序': op['operation_name'],
                    '标准周期小时': '0.15' if seq == 1 else '0.2666667', '工序后等待小时': '0',
                    '生效日期': '2026/9/21', '状态': '生效', '数据来源': 'MOCK',
                    '周期模式': 'BY_QUANTITY', '标准数量': '5000', '计量单位': 'M',
                    '准备分钟': '0', '换型分钟': '0', '资源类型': 'MACHINE', '允许外协': '否'})
                rows.append(row)
            original = csv_payload(encode(rows), products, ops)
            async def upload(data):
                return await import_process_route_controller(UploadFile(filename='工艺.csv', file=io.BytesIO(data)), db, SimpleNamespace(tenant_id='1'))
            response = await upload(encode(rows))
            await db.flush()
            routes = await ProcessRouteService.get_list_service(db, '1', route_code=marker)
            route_id = routes[0]['id']
            steps = await ProcessOperationService.get_list_service(db, '1', route_id)
            ids = [step['id'] for step in steps]
            assert [step['standard_minutes'] for step in steps] == [9, 16]
            exported = frontend_export(routes, steps)
            reread = csv_payload(exported, products, ops)
            assert [r.model_dump() for r in original] == [r.model_dump() for r in reread], (original[0].model_dump(), reread[0].model_dump())
            await upload(exported)
            await db.flush()
            assert ids == [s['id'] for s in await ProcessOperationService.get_list_service(db, '1', route_id)]
            # Nonzero values and false/true, as well as an empty lead time, survive.
            changed = [dict(row) for row in rows]
            changed[0].update({'工序后等待小时': '1.5', '标准数量': '1234.5', '准备分钟': '7',
                               '换型分钟': '3', '允许外协': '是', '外协提前分钟': '75'})
            await upload(encode(changed))
            await db.flush()
            routes = await ProcessRouteService.get_list_service(db, '1', route_code=marker)
            steps = await ProcessOperationService.get_list_service(db, '1', route_id)
            assert ids == [s['id'] for s in steps]
            changed_parsed = csv_payload(encode(changed), products, ops)
            changed_exported = frontend_export(routes, steps)
            assert [r.model_dump() for r in changed_parsed] == [r.model_dump() for r in csv_payload(changed_exported, products, ops)]
            report.update(input_rows=rows, first_import=response.data, stored_after_nonzero_update=steps,
                complete_18_column_roundtrip=True, spreadsheet_rounded_hours=[9,16],
                operation_column_uses_names=True, repeated_import_preserves_step_ids=True,
                nonzero_parameters_and_empty_lead_time_preserved=True)
            bound = (await db.execute(text('''SELECT DISTINCT r.id,r.route_code
                FROM public.xinlan_process_route r
                JOIN public.xinlan_process_operation p ON p.route_id=r.id AND p.tenant_id=r.tenant_id
                JOIN public.xinlan_schedule_task t ON t.process_operation_id=p.id AND t.tenant_id=r.tenant_id
                WHERE r.tenant_id='1' AND r.status='ACTIVE' ORDER BY r.id LIMIT 1'''))).mappings().first()
            if bound:
                async with db.begin_nested() as savepoint:
                    bound_routes = [r for r in await ProcessRouteService.get_list_service(db,'1',route_code=bound['route_code']) if r['id']==bound['id']]
                    bound_steps = await ProcessOperationService.get_list_service(db,'1',bound['id'])
                    before_ids = [s['id'] for s in bound_steps]
                    bound_csv = frontend_export(bound_routes,bound_steps)
                    await upload(bound_csv)
                    await db.flush()
                    assert before_ids == [s['id'] for s in await ProcessOperationService.get_list_service(db,'1',bound['id'])]
                    report['referenced_route_unchanged_reimport'] = True
                    changed_rows = list(csv.DictReader(io.StringIO(bound_csv.decode('utf-8-sig'))))
                    changed_rows[0]['标准周期小时'] = str(float(changed_rows[0]['标准周期小时']) + 1)
                    try:
                        await upload(encode(changed_rows))
                    except CustomException as exc:
                        assert '排产任务引用' in str(exc)
                        report['referenced_route_parameter_changes_blocked'] = True
                    else:
                        raise AssertionError('referenced route parameter change must be rejected')
                    await savepoint.rollback()
            else:
                report['referenced_route_test'] = 'SKIPPED: no referenced active route in database'
            await db.rollback()
            after = await snapshot()
            assert before == after
            report.update(before=before, after=after, rollback_verified=True)
        finally:
            await db.rollback()
            await engine.dispose()
    output = BASE.parent / 'deploy/process_system_csv_verified_20261102.json'
    output.write_text(json.dumps(report, ensure_ascii=False, default=str, indent=2) + '\n', encoding='utf-8')
    print('PASS: original 18 columns import -> PostgreSQL -> real frontend export -> reimport; names, 9/16 minutes, nonzero and blank values, stable IDs; all test rows rolled back')
    print(output)


if __name__ == '__main__':
    asyncio.run(main())
