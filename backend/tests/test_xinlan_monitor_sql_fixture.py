"""生产进度 SQL 的只读集成样例，供数据库探测脚本执行，无业务数据写入。"""
from sqlalchemy import text
import os
import pytest
from app.plugin.module_xinlan.order_progress.service import _PROGRESS_SQL, _sum_metrics, _to_output


def fixture_sql(shared=False):
    fixtures = {
        'xinlan_production_report': "SELECT 1 id, '1'::text tenant_id, 20 task_id, 2 batch_id, now() reported_at, 500::numeric good_qty, 0 scrap_qty, true is_valid",
        'xinlan_purchase_requirement': 'SELECT NULL::bigint batch_id, \'1\'::text tenant_id, 0::numeric shortage_qty, 0::numeric received_qty WHERE false',
        'xinlan_production_batch': "SELECT '1'::text tenant_id, 1 production_order_id, 1 route_id, id, 'B'||id batch_no, quantity::numeric, 'READY'::text status FROM (VALUES (1,2000),(2,3000)) b(id,quantity)",
        'xinlan_schedule_task': "SELECT '1'::text tenant_id, id, batch_id, process_operation_id, 1 plan_id, status, process_operation_id sequence_no, now() start_at, now()+interval '1 hour' end_at, now() updated_time FROM (VALUES (10,1,1,'PLANNED'),(11,2,1,'COMPLETED'),(20,2,2,'RUNNING')) t(id,batch_id,process_operation_id,status)",
        'xinlan_schedule_task_batch': "SELECT 11 task_id, 1 batch_id" if shared else 'SELECT 11 task_id, 2 batch_id',
        'xinlan_schedule_plan': "SELECT 1 id, '1'::text tenant_id, 'CONFIRMED'::text status",
        'xinlan_process_operation': "SELECT '1'::text tenant_id, 1 route_id, id, id operation_id FROM (VALUES (1),(2)) o(id)",
        'xinlan_operation': "SELECT '1'::text tenant_id, id, operation_code, operation_code operation_name FROM (VALUES (1,'DYE'),(2,'WEAVING')) o(id,operation_code)",
        'xinlan_sales_order': "SELECT '1'::text tenant_id, 1 id, 'TEST'::text sales_order_no, '测试备注'::text remark, current_date order_date, current_date+30 promised_date, 1 customer_id, 'ACTIVE'::text status",
        'xinlan_sales_order_line': "SELECT '1'::text tenant_id, 1 id, 1 sales_order_id, 1 product_id, 5000::numeric quantity, 'ACTIVE'::text status",
        'xinlan_production_order': "SELECT '1'::text tenant_id, 1 id, 1 sales_order_line_id, 'MO'::text production_order_no, 5000::numeric quantity, 'ACTIVE'::text status",
        'xinlan_customer': "SELECT '1'::text tenant_id, 1 id, 'TEST'::text customer_name",
        'xinlan_product': "SELECT '1'::text tenant_id, 1 id, 'TEST'::text product_name",
    }
    if shared:
        # 一个合缸任务完成5000米，按2000/3000分摊，不得给两个批次各记5000。
        fixtures['xinlan_production_report'] += " UNION ALL SELECT 2, '1', 11, 2, now(), 5000, 0, true"
    query = str(_PROGRESS_SQL)
    for table in fixtures:
        query = query.replace('public.'+table+' ', 'fixture_'+table+' ')
        query = query.replace('public.'+table+'\n', 'fixture_'+table+'\n')
    ctes = ',\n'.join('fixture_'+table+' AS ('+sql+')' for table, sql in fixtures.items())
    return text(query.replace('WITH latest_report AS', 'WITH '+ctes+', latest_report AS', 1))


def verify_sql_fixture(connection):
    for shared in (False, True):
        rows = [dict(r) for r in connection.execute(fixture_sql(shared), {
            'tenant_id': '1', 'sales_order_no': None, 'production_only': False,
        }).mappings()]
        result = _to_output(rows[0], _sum_metrics(rows))
        assert result['qty'] == 5000
        assert result['weave'] == 10
        assert result['dye'] == (100 if shared else 60)
        assert result['progress'] == (55 if shared else 35)


def test_progress_fixture_supplies_status_columns_and_production_filter_parameter():
    sql = str(fixture_sql())
    assert "'ACTIVE'::text status" in sql
    assert "production_order_no, 5000::numeric quantity, 'ACTIVE'::text status" in sql
    assert ":production_only = FALSE OR po.id IS NOT NULL" in sql


@pytest.mark.skipif(not os.getenv('MONITOR_TEST_DATABASE_URL'), reason='需要显式设置只读集成测试数据库连接')
def test_progress_sql_split_and_merge_read_only():
    from sqlalchemy import create_engine
    engine = create_engine(os.environ['MONITOR_TEST_DATABASE_URL'])
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql('SET TRANSACTION READ ONLY')
            verify_sql_fixture(connection)
            connection.rollback()
    finally:
        engine.dispose()
