from datetime import datetime, timedelta, timezone
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from pydantic import ValidationError
from app.plugin.module_xinlan.schedule.mes_dispatch import _yarn_pick_status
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


def test_only_wms_picked_outbound_rows_count_as_actual_yarn_picking():
    result = Mock()
    result.mappings.return_value.all.return_value = [
        dict(batch_no='B-NONE', required_count=2, matched_count=0, unresolved_count=0, picked_at=None),
        dict(batch_no='B-PARTIAL', required_count=2, matched_count=1, unresolved_count=0, picked_at=None),
        dict(batch_no='B-COMPLETE', required_count=2, matched_count=2, unresolved_count=0, picked_at=None),
        dict(batch_no='B-UNKNOWN', required_count=0, matched_count=0, unresolved_count=1, picked_at=None),
    ]
    session = SimpleNamespace(execute=AsyncMock(return_value=result))

    states = asyncio.run(_yarn_pick_status(
        session, 'tenant-A', ['B-NONE', 'B-PARTIAL', 'B-COMPLETE', 'B-UNKNOWN']
    ))

    assert states['B-NONE']['status'] == 'PENDING'
    assert states['B-PARTIAL']['status'] == 'IN_PROGRESS'
    assert states['B-COMPLETE']['status'] == 'COMPLETED'
    assert states['B-UNKNOWN']['status'] == 'PENDING'
    assert states['B-PARTIAL']['matched_yarn_count'] == 1
    assert states['B-PARTIAL']['required_yarn_count'] == 2
    sql, params = session.execute.call_args.args
    sql_text = str(sql)
    assert "upper(trim(COALESCE(i.source_system, ''))) = 'WMS-PICKED'" in sql_text
    assert "upper(trim(i.lot_no)) LIKE 'PICK-%'" in sql_text
    assert 'material_received_qty' not in sql_text
    assert 'shortage_qty' not in sql_text
    assert params == {'t': 'tenant-A', 'b': ['B-NONE', 'B-PARTIAL', 'B-COMPLETE', 'B-UNKNOWN']}
