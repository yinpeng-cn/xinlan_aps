"""Real source mapping with rollback; never fabricate missing factory suppliers."""
import asyncio
import importlib.util
import os
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.plugin.module_xinlan.yarn.service import YarnService


def test_supplier_and_history_contract():
    for value in [None, [], {}, {'supplier': None}, {'supplier': 'null'}, {'supplier': '  '}]:
        assert YarnService._supplier_name(SimpleNamespace(daily_history=value)) is None
    assert YarnService._supplier_name(SimpleNamespace(daily_history={'supplier': ' 大华 '})) == '大华'
    assert YarnService._history_series({'supplier': '大华', 'usage_history': [1, '2.5']}) == [Decimal(1), Decimal('2.5')]
    assert YarnService._history_series({'supplier': '大华'}) is None


@pytest.mark.skipif(not os.getenv('XINLAN_ARRIVAL_TEST_DATABASE_URL'), reason='explicit rollback DB URL required')
def test_supplier_mapping_keeps_existing_values_and_is_idempotent():
    asyncio.run(mapping_contract())


async def mapping_contract():
    path = Path(__file__).parents[3] / 'node_red_aps_safe_migration/fix_yarn_suppliers.py'
    spec = importlib.util.spec_from_file_location('supplier_patch', path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    engine = create_async_engine(os.environ['XINLAN_ARRIVAL_TEST_DATABASE_URL'])
    try:
        async with engine.connect() as conn:
            tx = await conn.begin()
            try:
                await conn.execute(text("""CREATE TEMP TABLE supplier_test_material AS
                    SELECT row_number() over(order by code) id, '1'::text tenant_id,code material_code,'YARN'::text material_type
                    FROM (SELECT DISTINCT upper(trim(yarnstyle)) code FROM stg.stg_raw_srm_wms_yarnindtl
                          WHERE nullif(trim(gongyingshang),'') IS NOT NULL ORDER BY 1 LIMIT 3) x"""))
                assert await conn.scalar(text('select count(*) from supplier_test_material')) == 3
                await conn.execute(text('CREATE TEMP TABLE supplier_test_profile (LIKE public.xinlan_yarn_material_profile INCLUDING DEFAULTS)'))
                await conn.execute(text("""INSERT INTO supplier_test_profile
                    (id,tenant_id,material_id,yarn_type,safety_stock,daily_history,updated_time)
                    VALUES (1,'1',1,'warp',12.5,'[1,2.5]',CURRENT_TIMESTAMP),
                           (2,'1',2,'weft',20,'{"supplier":"已核实厂家","other":"保留"}',CURRENT_TIMESTAMP)"""))
                sql = module.supplier_sql('supplier_test_profile', 'supplier_test_material')
                for _ in range(2):
                    for part in sql.split(';'):
                        if part.strip(): await conn.execute(text(part))
                rows = (await conn.execute(text('select * from supplier_test_profile order by material_id'))).mappings().all()
                assert len(rows) == 3
                assert rows[0]['safety_stock'] == Decimal('12.5') and rows[0]['yarn_type'] == 'warp'
                assert rows[0]['daily_history']['usage_history'] == [1,2.5]
                assert rows[0]['daily_history']['supplier']
                assert rows[1]['daily_history'] == {'supplier':'已核实厂家','other':'保留'}
                assert rows[2]['daily_history']['supplier'] and rows[2]['safety_stock'] == 0
            finally:
                await tx.rollback()
    finally:
        await engine.dispose()
