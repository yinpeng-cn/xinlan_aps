"""Inventory-only seed filtering; test data stays in connection-local temp tables."""
import asyncio

import asyncpg


def _inventory_receipt_query(sql):
    start = sql.index('WITH inb AS (', sql.index('TRUNCATE TABLE stg.stg_clean_inventory_lot;'))
    end = sql.index(',\noutb AS (', start)
    return sql[start:end]


def test_demo_receipt_filter_is_scoped_to_inventory(node_red_migration_sql):
    sql = node_red_migration_sql
    predicate = "coalesce(memo, '') NOT LIKE '辅助排程测试：备货入库%'"
    assert sql.count('APS_INVENTORY_DEMO_FILTER_V1') == 1
    assert sql.count(predicate) == 1
    assert predicate in _inventory_receipt_query(sql)
    assert 'APS_YARN_SOURCE_INTEGRITY_V1_BEGIN' not in sql
    assert 'APS_YARN_RETURN_MAPPING_V1_BEGIN' not in sql


def test_real_receipts_preserved_and_explicit_seed_receipts_excluded(node_red_migration_sql, node_red_test_dsn):
    asyncio.run(_verify(_inventory_receipt_query(node_red_migration_sql), node_red_test_dsn))


async def _verify(receipt_query, dsn):
    connection = await asyncpg.connect(dsn)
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
            query = receipt_query.replace('stg.stg_raw_srm_wms_yarnindtl','pg_temp.inventory_filter_receipts').replace('stg.stg_raw_srm_wms_yarnin','pg_temp.inventory_filter_headers') + ' SELECT * FROM inb'
            rows = {r['barcode']:r for r in await connection.fetch(query)}
            assert set(rows) == {'REAL','REAL-STK'}
            assert rows['REAL']['in_qty'] == 15
            assert rows['REAL-STK']['report_res'] is None
            assert await connection.fetchval('SELECT count(*) FROM inventory_filter_receipts') == 4
    finally:
        await connection.close()
