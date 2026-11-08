"""Inventory-only seed filtering; test data stays in connection-local temp tables."""
import asyncio
import importlib.util
from pathlib import Path

import asyncpg
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[3]
MIGRATION = ROOT / 'node_red_aps_safe_migration'
spec = importlib.util.spec_from_file_location('inventory_filter', MIGRATION / 'fix_yarn_inventory_demo_filter.py')
patch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(patch)


def test_patch_changes_inventory_receipts_only():
    sql = (MIGRATION / '99_all_in_one_corrected.sql').read_text(encoding='utf8')
    original = sql.replace('\n' + patch.PREDICATE, '')
    assert patch.patch_sql(original) == sql
    assert patch.patch_sql(sql) == sql
    assert sql.count(patch.MARKER) == 1
    assert 'APS_YARN_SOURCE_INTEGRITY_V1_BEGIN' not in sql
    assert 'APS_YARN_RETURN_MAPPING_V1_BEGIN' not in sql


def test_real_receipts_preserved_and_explicit_seed_receipts_excluded():
    asyncio.run(_verify())


async def _verify():
    env = dotenv_values(ROOT / 'basic_framework-master/backend/env/.env.dev')
    connection = await asyncpg.connect(host=env['DATABASE_HOST'], port=int(env['DATABASE_PORT']),
        database=env['DATABASE_NAME'], user=env['DATABASE_USER'], password=env['DATABASE_PASSWORD'])
    try:
        async with connection.transaction():
            await connection.execute('''CREATE TEMP TABLE inventory_filter_receipts (
                id text,mid text,barcode text,yarnstyle text,place_name text,inqty numeric,made_date timestamp,
                expire timestamp,report_res text,memo text) ON COMMIT DROP''')
            await connection.executemany('INSERT INTO inventory_filter_receipts(barcode,yarnstyle,inqty,report_res,memo) VALUES($1,$2,$3,$4,$5)',[
                ('REAL','Y1',12,'合格',None),('REAL','Y1',3,'合格','正常采购'),
                ('TEST-STK','Y2',100,'合格','辅助排程测试：备货入库现货批次'),
                ('REAL-STK','Y3',7,'待检','正常入库'),
            ])
            await connection.execute('CREATE TEMP TABLE inventory_filter_headers(id text,in_type text) ON COMMIT DROP')
            sql = (MIGRATION / '99_all_in_one_corrected.sql').read_text(encoding='utf8')
            start = sql.index('WITH inb AS (',sql.index('TRUNCATE TABLE stg.stg_clean_inventory_lot;'))
            end = sql.index(',\noutb AS (',start)
            query = sql[start:end].replace('stg.stg_raw_srm_wms_yarnindtl','pg_temp.inventory_filter_receipts').replace('stg.stg_raw_srm_wms_yarnin','pg_temp.inventory_filter_headers') + ' SELECT * FROM inb'
            rows = {r['barcode']:r for r in await connection.fetch(query)}
            assert set(rows) == {'REAL','REAL-STK'}
            assert rows['REAL']['in_qty'] == 15
            assert rows['REAL-STK']['report_res'] is None
            assert await connection.fetchval('SELECT count(*) FROM inventory_filter_receipts') == 4
    finally:
        await connection.close()
