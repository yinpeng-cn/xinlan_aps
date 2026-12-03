import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.dependencies import db_getter
from app.plugin.module_xinlan.production_batch.controller import ProductionBatchRouter
from app.plugin.module_xinlan.production_batch.production_stage import load_mes_order_facts
from app.plugin.module_xinlan.production_batch.summary import list_order_summaries


def session_with(row):
    result = Mock()
    result.mappings.return_value.one.return_value = row
    return SimpleNamespace(execute=AsyncMock(return_value=result))


def test_summary_page_is_one_bound_query_and_keeps_total_on_empty_page():
    session = session_with({"total": 1024, "items": []})
    result = asyncio.run(list_order_summaries(session, "tenant-test", 7, 200))
    assert result == {"items": [], "total": 1024, "page": 7, "page_size": 200, "has_more": False}
    session.execute.assert_awaited_once()
    _, params = session.execute.call_args.args
    assert params == {"tenant_id": "tenant-test", "page_size": 200, "offset": 1200}


@pytest.mark.parametrize("page,page_size", [(0, 200), (-1, 200), (1, 0), (1, 201)])
def test_internal_summary_calls_cannot_bypass_page_bounds(page, page_size):
    session = session_with({})
    with pytest.raises(ValueError):
        asyncio.run(list_order_summaries(session, "1", page, page_size))
    session.execute.assert_not_called()


def test_summary_http_validates_pages_and_uses_authenticated_tenant(monkeypatch):
    async def empty_stage_facts(*_args, **_kwargs):
        return {1: {"production_stage": "待确认"}}

    monkeypatch.setattr(
        "app.plugin.module_xinlan.production_batch.summary.load_production_stage_facts",
        empty_stage_facts,
    )
    session = session_with({
        "total": 2,
        "items": [{"production_order_no": "PO-1", "production_order_id": 1, "detail_loaded": False}],
    })
    app = FastAPI()
    app.include_router(ProductionBatchRouter)
    route = next(r for r in ProductionBatchRouter.routes if r.path.endswith("/order-summaries"))
    permission = next(
        d.call for d in route.dependant.dependencies if type(d.call).__name__ == "AuthPermission"
    )
    assert permission.permissions == ["module_xinlan:schedule:query"]
    app.dependency_overrides[db_getter] = lambda: session
    app.dependency_overrides[permission] = lambda: SimpleNamespace(tenant_id="tenant-authenticated")
    client = TestClient(app)
    for query in ["page=0", "page_size=201", "page_size=0"]:
        assert client.get("/production-batches/order-summaries?" + query).status_code == 422
    session.execute.assert_not_called()
    response = client.get("/production-batches/order-summaries?page_size=1")
    assert response.status_code == 200
    assert response.json()["data"]["has_more"] is True
    assert session.execute.call_args_list[0].args[1]["tenant_id"] == "tenant-authenticated"


def test_mes_order_facts_distinguish_dispatch_from_sending():
    tables = Mock()
    tables.one.return_value = (True, True)
    session = SimpleNamespace(execute=AsyncMock(side_effect=[
        tables, [(1, True, False), (2, False, True), (3, False, False)],
    ]))
    facts = asyncio.run(load_mes_order_facts(session, "tenant-test", [3, 1, 2, 1]))
    assert facts == {
        1: {"mes_dispatched": True, "mes_withdraw_blocked": True},
        2: {"mes_dispatched": False, "mes_withdraw_blocked": True},
        3: {"mes_dispatched": False, "mes_withdraw_blocked": False},
    }
    query, params = session.execute.call_args.args
    assert "public.xinlan_mes_erp_sequence" in str(query)
    assert "d.status='SENDING'" in str(query)
    assert params == {"tenant_id": "tenant-test", "order_ids": [1, 2, 3]}
