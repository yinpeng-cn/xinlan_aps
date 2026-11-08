from datetime import datetime, timezone
import pytest
from app.plugin.module_xinlan.order.schema import SalesOrderUpdateSchema

def test_explicit_time_not_truncated_by_order_api():
    row=SalesOrderUpdateSchema(promised_date='2026-11-27 17:30')
    assert str(row.promised_date)=='2026-11-27'
    assert row.promised_at.astimezone(timezone.utc)==datetime(2026,11,27,9,30,tzinfo=timezone.utc)
    row=SalesOrderUpdateSchema(promised_at='2026-11-27T09:30:00Z')
    assert str(row.promised_date)=='2026-11-27'
    assert SalesOrderUpdateSchema(promised_date='2026-11-27').promised_at is None
    with pytest.raises(ValueError):
        SalesOrderUpdateSchema(promised_date='2026-11-26',promised_at='2026-11-27T09:30:00Z')
