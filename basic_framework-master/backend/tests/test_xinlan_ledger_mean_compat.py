import asyncio
from decimal import Decimal
from unittest.mock import AsyncMock,patch
from app.plugin.module_xinlan.resource.beam_history import summarize_ledger_mean,beam_demand_quantity,ledger_baseline_groups
from app.plugin.module_xinlan.schedule.service import ScheduleService

def rows():
    return [dict(id=i,capacity=m,beam_type='A',specification='S') for i,m in enumerate((1000,2000,5000),1)]


def test_compact_baseline_keeps_exact_mean_and_all_sample_ids():
    data = rows() + [dict(id=4,capacity=1500,beam_type='B',specification='T')]
    compact = ledger_baseline_groups(data)
    expected = dict(
        plant=summarize_ledger_mean(data),
        types=[dict(beam_type=t,**summarize_ledger_mean(data,t)) for t in ['A','B']],
        specs=[dict(beam_type=t,specification=s,**summarize_ledger_mean(data,t,s)) for t,s in [('A','S'),('B','T')]],
    )
    for group in [expected['plant'],*expected['types'],*expected['specs']]:
        group.pop('sample_values')
    assert compact == expected
    assert compact['plant']['sample_ids'] == [1,2,3,4]
    assert beam_demand_quantity(8000,compact['specs'][0]) == 3
    assert 'sample_values' in summarize_ledger_mean(data)


def test_baseline_does_not_rescan_full_ledger_for_each_specification():
    class CountedRows(list):
        scans = 0
        def __iter__(self):
            self.scans += 1
            return super().__iter__()
    data = CountedRows(dict(id=i,capacity=2000,beam_type='A',specification=str(i)) for i in range(1000))
    result = ledger_baseline_groups(data)
    assert len(result['specs']) == 1000
    assert data.scans == 2  # grouping and the tenant mean, independent of group count
    assert result['plant']['sample_count'] == 1000
    assert result['plant']['meters_decimal'] == '2000'

def test_legacy_mean_not_median_and_exact_integer_boundary():
    mean=summarize_ledger_mean(rows(),'A','S')
    assert mean['sample_count']==3 and mean['meters_numerator']==8000 and mean['meters_denominator']==3
    assert beam_demand_quantity(5000,mean)==2
    assert beam_demand_quantity(8000,mean)==3
    assert mean['compatibility_fallback'] and mean['level']=='TYPE_SPEC'

def test_legacy_hierarchy_and_invalid_lengths():
    data=rows()+[dict(id=4,capacity=3000,beam_type='B',specification='T')]
    assert summarize_ledger_mean(data,'A','missing')['level']=='TYPE'
    assert summarize_ledger_mean(data,'missing','missing')['level']=='TENANT'
    invalid=[dict(id=i,capacity=m) for i,m in enumerate((None,0,-1,'NaN','Infinity',6000,12000))]
    assert not summarize_ledger_mean(invalid)['meters']

def test_matched_history_always_wins_over_ledger():
    async def run():
        h=dict(meters=1500,meters_decimal='1500',sample_count=2,level_label='HISTORY')
        with patch('app.plugin.module_xinlan.schedule.service.beam_meters_statistics',new=AsyncMock(return_value={})), \
             patch('app.plugin.module_xinlan.schedule.service.pick_beam_meters',return_value=h), \
             patch('app.plugin.module_xinlan.schedule.service.ledger_mean_fallback',new=AsyncMock()) as ledger:
            result=await ScheduleService._beam_demand_from_history(None,'1','A','S',Decimal(3000),product_category='C',yarn_spec='Y')
        assert result['qty']==2 and not result['compatibility_fallback']
        ledger.assert_not_awaited()
    asyncio.run(run())

def test_missing_history_uses_audited_mean_or_blocks_when_both_missing():
    async def run():
        for sample,expected in [(summarize_ledger_mean(rows(),'A','S'),'OK'),(dict(meters=None),'NO_HISTORY')]:
            with patch('app.plugin.module_xinlan.schedule.service.beam_meters_statistics',new=AsyncMock(return_value={})), \
                 patch('app.plugin.module_xinlan.schedule.service.pick_beam_meters',return_value=dict(meters=None,reason='NO_HISTORY')), \
                 patch('app.plugin.module_xinlan.schedule.service.ledger_mean_fallback',new=AsyncMock(return_value=sample)):
                result=await ScheduleService._beam_demand_from_history(None,'1','A','S',Decimal(5000),product_category='C',yarn_spec='Y')
            assert result['status']==expected
            if expected=='OK':
                assert result['qty']==2 and result['basis_source']=='LEDGER_COMPATIBILITY'
                assert result['sample_ids']==[1,2,3] and result['history_status']=='NO_HISTORY'
                assert result['warning'] and result['rule_version']
    asyncio.run(run())
