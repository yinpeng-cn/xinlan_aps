from scripts.normalize_legacy_batch_numbers import replace_batch_refs


def test_current_batch_refs_change_but_source_provenance_does_not():
    old='ZL261120005'; new='PB-MW262018-P02'
    summary={'merge_groups':[{'members':[{'batch_id':77,'batch_no':old,'quantity':2442}]}],
             'source_plan_no':old,'notes':'历史来源 '+old}
    result=replace_batch_refs(summary,{old:new})
    assert result['merge_groups'][0]['members'][0]=={'batch_id':77,'batch_no':new,'quantity':2442}
    assert result['source_plan_no']==old and result['notes']==summary['notes']
    assert summary['merge_groups'][0]['members'][0]['batch_no']==old


def test_unrelated_batches_are_preserved():
    original={'members':[{'batch_no':'PB-MW262018-P01','no':'existing','batch_id':83}]}
    assert replace_batch_refs(original,{'ZL261120005':'PB-MW262018-P02'})==original
