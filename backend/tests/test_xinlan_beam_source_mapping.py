"""Execute Node-RED source view against temporary PG fixtures, rollback only."""
import os
from pathlib import Path
import pytest
import psycopg

URL=os.getenv('XINLAN_BEAM_TEST_DATABASE_URL')
pytestmark=pytest.mark.skipif(not URL,reason='requires explicit PG rollback URL')

def test_actual_source_identity_not_just_barcode_and_time():
    sql=(Path(__file__).resolve().parents[2]/'node_red_aps_safe_migration/053_beam_oracle_event_candidates.sql').read_text(encoding='utf-8')
    replacements={
      'CREATE OR REPLACE VIEW stg.v_beam_oracle_event_candidates':'CREATE TEMP VIEW actual_candidate_probe',
      'stg.stg_raw_x_zhizaozhizhougongyika':'pg_temp.source_card_probe',
      'public.xinlan_beam':'pg_temp.source_beam_probe',
      'public.xinlan_production_batch':'pg_temp.source_batch_probe',
      'public.xinlan_production_order':'pg_temp.source_order_probe',
      'public.xinlan_sales_order_line':'pg_temp.source_line_probe',
      'public.xinlan_product':'pg_temp.source_product_probe'}
    for a,b in replacements.items():sql=sql.replace(a,b)
    with psycopg.connect(URL.replace('postgresql+psycopg://','postgresql://')) as conn:
      try:
        c=conn.cursor()
        c.execute("CREATE TEMP TABLE source_beam_probe(id bigint,tenant_id text,beam_code text,occupancy_cycle_id text,status text,current_batch_id bigint,cycle_started_at timestamptz)")
        c.execute("INSERT INTO source_beam_probe VALUES(1,'1','B1','CURRENT','OCCUPIED',1,now()-interval '3 days'),(2,'1','B2','CURRENT2','OCCUPIED',NULL,now()-interval '3 days')")
        c.execute('CREATE TEMP TABLE source_batch_probe(id bigint,tenant_id text,production_order_id bigint)')
        c.execute("INSERT INTO source_batch_probe VALUES(1,'1',1)")
        c.execute('CREATE TEMP TABLE source_order_probe(id bigint,tenant_id text,production_order_no text,sales_order_line_id bigint)')
        c.execute("INSERT INTO source_order_probe VALUES(1,'1','MW252001-01',1)")
        c.execute('CREATE TEMP TABLE source_line_probe(id bigint,tenant_id text,product_id bigint)')
        c.execute("INSERT INTO source_line_probe VALUES(1,'1',1)")
        c.execute('CREATE TEMP TABLE source_product_probe(id bigint,tenant_id text,product_code text)')
        c.execute("INSERT INTO source_product_probe VALUES(1,'1','MODEL-A')")
        c.execute('CREATE TEMP TABLE source_card_probe(id text,zhizhoutiaomao text,status text,po text,item text,shangzhoushijian timestamp,liaojishijian timestamp)')
        samples=[('valid','B1','已了机','MW252001-1','MODEL-A'),
          ('null_status','B1',None,'MW252001-1','MODEL-A'),
          ('wrong_order','B1','已了机','MW252001-2','MODEL-A'),
          ('wrong_model','B1','已了机','MW252001-1','MODEL-B'),
          ('null_order','B1','已了机',None,'MODEL-A'),
          ('null_item','B1','已了机','MW252001-1',None),
          ('old_mount','B1','已了机','MW252001-1','MODEL-A'),
          ('no_batch','B2','已了机','MW252001-1','MODEL-A'),
          ('base_only','B1','已了机','MW252001','MODEL-A')]
        for sample in samples:
          c.execute("INSERT INTO source_card_probe VALUES (%s,%s,%s,%s,%s,(now()-interval '2 days') AT TIME ZONE 'Asia/Shanghai',(now()-interval '1 day') AT TIME ZONE 'Asia/Shanghai')",sample)
        c.execute("UPDATE source_card_probe SET shangzhoushijian=(now()-interval '4 days') AT TIME ZONE 'Asia/Shanghai' WHERE id='old_mount'")
        c.execute(sql)
        c.execute('SELECT source_card_id,blocking_reason FROM actual_candidate_probe')
        results=dict(c.fetchall())
        assert results=={'valid':None,'null_status':'SOURCE_NOT_ACTUALLY_OFF',
          'wrong_order':'SOURCE_ORDER_CYCLE_MISMATCH','wrong_model':'SOURCE_PRODUCT_CYCLE_MISMATCH',
          'null_order':'SOURCE_ORDER_CYCLE_MISMATCH','null_item':'SOURCE_PRODUCT_CYCLE_MISMATCH',
          'old_mount':'STALE_PREVIOUS_CYCLE','no_batch':'MISSING_CYCLE_ORDER_PRODUCT',
          'base_only':'SOURCE_ORDER_CYCLE_MISMATCH'}
      finally:conn.rollback()
