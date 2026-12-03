import asyncio

import pytest

from app.plugin.module_xinlan.readiness.service import ReadinessService


@pytest.mark.parametrize(("supply", "state", "summary"), [
    ({}, "ok", "且无缺口"),
    ({"has_shortage": True}, "warn", "存在最晚备齐风险"),
    ({"has_spot_shortage": True}, "warn", "存在最晚备齐风险"),
    ({"purchase_arrival_risk": "BUFFER_RISK"}, "warn", "存在最晚备齐风险"),
    ({"purchase_arrival_risk": "LATE"}, "warn", "存在最晚备齐风险"),
])
def test_yarn_readiness_returns_consistent_status(supply, state, summary):
    yarn = {"material_code": "Y1", "requirement_known": True, "inventory_data_synced": True, **supply}
    result = asyncio.run(ReadinessService._check_yarn(
        None, "1", {}, [{"kind": "dye", "task_id": 1, "task_no": "D1"}], {1: {"yarns": [yarn]}},
    ))
    assert result["state"] == state
    assert summary in result["status"]
    if state == "warn":
        assert result["level"] == "soft"
