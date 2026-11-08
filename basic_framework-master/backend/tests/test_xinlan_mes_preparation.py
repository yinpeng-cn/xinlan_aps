from datetime import datetime, timedelta, timezone
import pytest
from pydantic import ValidationError
from app.plugin.module_xinlan.schedule.schema import MesReceiptSchema


def valid(**changes):
    data=dict(dispatch_no='DSP-1',receipt_no='R-1',source='MES',stage='YARN',
              status='IN_PROGRESS',actual_at=datetime.now(timezone.utc)-timedelta(minutes=1))
    data.update(changes)
    return data


@pytest.mark.parametrize('stage', ['DYE','WEAVE','整经',''])
def test_only_preparation_stages_are_accepted(stage):
    with pytest.raises(ValidationError):
        MesReceiptSchema(**valid(stage=stage))


@pytest.mark.parametrize('changes', [dict(source='  '),dict(receipt_no=' '),dict(dispatch_no=' '),
    dict(actual_at=datetime.now(timezone.utc)+timedelta(days=1)),dict(actual_at='2026-01-01T00:00:00')])
def test_receipt_requires_identity_and_real_aware_time(changes):
    with pytest.raises(ValidationError):
        MesReceiptSchema(**valid(**changes))


def test_whitespace_normalized_for_idempotency():
    result=MesReceiptSchema(**valid(source=' MES ',receipt_no=' R-1 '))
    assert result.source=='MES' and result.receipt_no=='R-1'


@pytest.mark.parametrize('stage',['YARN','WARP'])
@pytest.mark.parametrize('status',['PENDING','IN_PROGRESS','COMPLETED','FAILED'])
def test_supported_preparation_statuses(stage,status):
    result=MesReceiptSchema(**valid(stage=stage,status=status))
    assert result.stage==stage and result.status==status
