import csv
import io
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID
import pytest
from app.plugin.module_xinlan.schedule.mes_export import build_csv, validate_rows, fingerprint, COLUMNS

START=datetime(2026,11,3,tzinfo=timezone.utc)

def tasks(batch='PB-1',source='D-1',product='P-1',qty=40,end_qty=40):
    common=dict(tenant_id='1',batch_no=batch,source_detail_key=source,product_code=product,
      sales_order_no='ORDER-01',plan_id=3,plan_status='CONFIRMED',plan_name='正式方案',task_status='SCHEDULED',lock_state='LOCKED',
      batch_qty=qty,cumulative_qty=end_qty,member_qty=qty,machine_code='M1',workshop_name='车间',selected_beam_type='实选轴型',
      detail=dict(idkey=source,batchno='2',orderqty='1000',jingchangamount='100',peibuamount='110',
                  orderunit='M',item_c_spec='规格,带逗号',shangjizuzhi='组织',fyproductcode='片染'))
    return [dict(common,task_id=i+1,operation_name=stage,start_at=START+timedelta(hours=i),end_at=START+timedelta(hours=i+1))
            for i,stage in enumerate(['整经','片染','上机','织造'])]

def test_batch_window_50_columns_no_fake_execution_and_stable_uuid():
    rows=tasks();groups=validate_rows(rows,['PB-1']);revisions={'PB-1':(1,START)}
    content,exported,warnings=build_csv(groups,revisions)
    parsed=list(csv.DictReader(io.StringIO(content.lstrip('\ufeff'))))
    assert len(COLUMNS)==50 and list(parsed[0])[-1]=='GONGDANDTLID'
    assert len(parsed)==2 and [r['GONGXUNAME'] for r in parsed]==['织造工序','片染工序']
    assert [r['GONXUHAOS'] for r in parsed]==['1','2']
    assert all(r['STARTTIME']=='2026-11-03 08:00:00' and r['ENDTIME']=='2026-11-03 12:00:00' for r in parsed)
    assert all(r['JIHUALIANG']=='40' and r['PEIBUAMOUNT']=='110' for r in parsed)
    assert parsed[0]['ORDERID']=='2' and parsed[0]['GUIGE']=='规格,带逗号'
    assert all(r['SHENGCHANJINDU']==r['GONGDANID']==r['PLANNAME']=='' for r in parsed)
    assert all(r['GONGDANDTLID']=='' for r in parsed)
    assert str(UUID(parsed[0]['IDKEY']))==parsed[0]['IDKEY']
    assert build_csv(groups,revisions)[0]==content
    assert build_csv(groups,{'PB-1':(2,START)})[1][0]['IDKEY']!=exported[0]['IDKEY']
    assert warnings  # source fields missing, still exportable

def test_shared_task_member_batches_preserve_order_product():
    a=tasks(qty=40,end_qty=40);b=tasks('PB-2','D-2','P-2',60,60)
    # A shared physical dye task is included once for each member with own quantity.
    a[1]['task_id']=b[1]['task_id']=999
    content,rows,_=build_csv(validate_rows(a+b,['PB-1','PB-2']),{'PB-1':(1,START),'PB-2':(1,START)})
    assert len(rows)==4 and {r['ITEMNO'] for r in rows}=={'P-1','P-2'}
    assert len({r['IDKEY'] for r in rows})==4

@pytest.mark.parametrize('bad',['missing_header','unlocked','duplicate','quantity','two_plans'])
def test_invalid_identity_or_formal_schedule_blocks_export(bad):
    rows=tasks()
    if bad=='missing_header':rows[0]['detail']=None
    if bad=='unlocked':rows[0]['lock_state']='UNLOCKED'
    if bad=='duplicate':rows.append(rows[0])
    if bad=='quantity':rows[1]['member_qty']=1
    if bad=='two_plans':rows[0]['plan_id']=9
    with pytest.raises(ValueError):validate_rows(rows,['PB-1'])


def test_planned_qty_is_each_member_batch_quantity_not_detail_order_qty():
    a=tasks(qty=40,end_qty=40);b=tasks('PB-2',qty=60,end_qty=100)
    _,rows,_=build_csv(validate_rows(a+b,['PB-1','PB-2']),{'PB-1':(1,START),'PB-2':(1,START)})
    assert len(rows)==4
    assert {r['JIHUALIANG'] for r in rows if r['GONGDANDTLID']=='PB-1'}=={'40'}
    assert {r['JIHUALIANG'] for r in rows if r['GONGDANDTLID']=='PB-2'}=={'60'}
    assert {r['PEIBUAMOUNT'] for r in rows}=={'110'}


def test_raw_quantities_do_not_require_positive_production_denominator():
    rows=tasks()
    for t in rows:t['detail']['jingchangamount']='0'
    _,exported,_=build_csv(validate_rows(rows,['PB-1']),{'PB-1':(1,START)})
    assert all(r['JIHUALIANG']=='40' and r['PEIBUAMOUNT']=='110' for r in exported)


def test_extraction_counters_do_not_create_a_new_csv_revision():
    a=tasks();b=tasks()
    for t in a:t['detail'].update(etl_ts='old',etl_batch_id=1)
    for t in b:t['detail'].update(etl_ts='new',etl_batch_id=2)
    assert fingerprint(a)==fingerprint(b)
    for t in b:t['detail']['orderqty']='1001'
    assert fingerprint(a)!=fingerprint(b)


def test_selected_beam_models_repeat_across_stages_without_crossing_batches():
    a=tasks(); b=tasks('PB-2','D-2','P-2')
    for task in a+b:task['selected_beam_type']=None
    a[-1]['selected_beam_type']='必佳乐新、必佳乐旧'
    a[0]['selected_beam_type']='必佳乐新'
    b[-1]['selected_beam_type']='丰田'
    _,exported,_=build_csv(validate_rows(a+b,['PB-1','PB-2']),{'PB-1':(1,START),'PB-2':(1,START)})
    assert {r['ZHOULEI'] for r in exported if r['GONGDANDTLID']=='PB-1'}=={'必佳乐新、必佳乐旧'}
    assert {r['ZHOULEI'] for r in exported if r['GONGDANDTLID']=='PB-2'}=={'丰田'}
    assert {r['GONGXUNAME'] for r in exported}=={'片染工序','织造工序'}


def test_item_code_uses_dye_plan_productcode_per_stage():
    rows=tasks()
    for task in rows:
        task['pianran_productcode']='PR-CODE';task['shuran_productcode']='SR-CODE'
    _,exported,_=build_csv(validate_rows(rows,['PB-1']),{'PB-1':(1,START)})
    assert {r['ITEMBIANHAO'] for r in exported}=={'PR-CODE'}
    rows[1]['operation_name']='束染'
    _,exported,_=build_csv(validate_rows(rows,['PB-1']),{'PB-1':(1,START)})
    by_stage={r['GONGXUNAME']:r['ITEMBIANHAO'] for r in exported}
    assert by_stage=={'织造工序':'PR-CODE','束染工序':'SR-CODE'}


def test_missing_selected_beam_stays_empty_instead_of_using_order_requirement():
    rows=tasks()
    for task in rows:
        task['selected_beam_type']=None
        task['detail']['zhizhou']='订单要求，尚未选择实际织轴'
    _,exported,warnings=build_csv(validate_rows(rows,['PB-1']),{'PB-1':(1,START)})
    assert all(r['ZHOULEI']=='' for r in exported)
    assert any('ZHOULEI' in warning for warning in warnings)


def test_export_rule_change_requires_new_revision(monkeypatch):
    from app.plugin.module_xinlan.schedule import mes_export
    previous=fingerprint(tasks())
    monkeypatch.setattr(mes_export,'CSV_RULE_VERSION','different-approved-rule')
    assert fingerprint(tasks())!=previous


def test_approved_initial_status_weaving_workshop_and_production_length():
    rows=tasks()
    for task in rows:
        task['workshop_name']='染色二车间'
        task['pianran_nowplans']=['100']
    rows[-1]['workshop_name']='织造三车间'
    _,exported,_=build_csv(validate_rows(rows,['PB-1']),{'PB-1':(1,START)})
    assert [r['JIHUAZHUANGTAI'] for r in exported]==['织造工艺','计划整经']
    # 工厂 ZHIZAOJIAGONGHU 只写织造单位名，不带「织造」前缀。
    assert all(r['ZHIZAOJIAGONGHU']=='三车间' and r['CHANGDU']=='100' for r in exported)
    assert exported[1]['CHEJIAN']=='染色二车间'
    rows[1]['operation_name']='束染'
    _,exported,_=build_csv(validate_rows(rows,['PB-1']),{'PB-1':(1,START)})
    assert exported[1]['JIHUAZHUANGTAI']=='计划球经'


def test_factory_workshop_unit_name_and_row_sequence_per_batch():
    a=tasks();b=tasks('PB-2','D-2','P-2',60,60)
    a[-1]['workshop_name']='织造二分厂(未来工厂)';b[-1]['workshop_name']='织造二分厂(未来工厂)'
    _,exported,_=build_csv(validate_rows(a+b,['PB-1','PB-2']),{'PB-1':(1,START),'PB-2':(1,START)})
    assert {r['ZHIZAOJIAGONGHU'] for r in exported}=={'二分厂(未来工厂)'}
    for batch in ('PB-1','PB-2'):
        assert [r['GONXUHAOS'] for r in exported if r['GONGDANDTLID']==batch]==['1','2']


def test_missing_weaving_workshop_and_production_length_are_not_guessed():
    rows=tasks()
    rows[-1]['workshop_name']=None
    for task in rows:task['detail']['jingchangamount']=None
    _,exported,warnings=build_csv(validate_rows(rows,['PB-1']),{'PB-1':(1,START)})
    assert all(r['ZHIZAOJIAGONGHU']==r['CHANGDU']=='' for r in exported)
    assert any('ZHIZAOJIAGONGHU' in w for w in warnings)
    assert any('CHANGDU' in w for w in warnings)
