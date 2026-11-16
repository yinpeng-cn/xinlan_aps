"""人工调整输入须明确任务版本、时区与事务边界。"""
import pytest
from pydantic import ValidationError
from app.plugin.module_xinlan.schedule.schema import ScheduleManualAdjustBatchSchema


def payload(**overrides):
    return {'items': [{'task_id': 1, 'expected_version': 2,
                       'start_at': '2026-10-30T20:00:00+08:00',
                       'end_at': '2026-10-30T22:00:00+08:00'}],
            'reason': '  调整时窗  ', **overrides}


def test_manual_adjust_accepts_explicit_offset_and_trims_reason():
    batch = ScheduleManualAdjustBatchSchema(**payload())
    assert batch.reason == '调整时窗'
    assert batch.items[0].start_at.utcoffset().total_seconds() == 8 * 3600


@pytest.mark.parametrize('mutation', ['missing_version', 'duplicate', 'empty_reason', 'naive_time', 'reversed_time', 'too_many'])
def test_manual_adjust_rejects_ambiguous_or_unsafe_batch(mutation):
    data = payload()
    if mutation == 'missing_version': data['items'][0].pop('expected_version')
    elif mutation == 'duplicate': data['items'] *= 2
    elif mutation == 'empty_reason': data['reason'] = '   '
    elif mutation == 'naive_time': data['items'][0]['start_at'] = '2026-10-30T20:00:00'
    elif mutation == 'reversed_time': data['items'][0]['end_at'] = '2026-10-30T19:00:00+08:00'
    elif mutation == 'too_many': data['items'] = [dict(data['items'][0], task_id=i+1) for i in range(257)]
    with pytest.raises(ValidationError):
        ScheduleManualAdjustBatchSchema(**data)
