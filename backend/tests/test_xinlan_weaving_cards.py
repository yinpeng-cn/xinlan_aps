import asyncio
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.dependencies import db_getter
from app.plugin.module_xinlan.production_batch.controller import ProductionBatchRouter
from app.plugin.module_xinlan.production_batch.weaving_cards import (
    list_weaving_cards,
    save_weaving_card_efficiency,
)


def session_with(row):
    result = Mock()
    result.mappings.return_value.one.return_value = row
    result.mappings.return_value.one_or_none.return_value = row
    return SimpleNamespace(execute=AsyncMock(return_value=result), commit=AsyncMock())


def test_list_weaving_cards_is_bounded_and_preserves_source_text():
    card = {
        "id": "00017",
        "zhizhouhao": "00021",
        "zhijihao": "0003",
        "item": "0000008",
        "chesu": "12.5",
        "efficiency_percent": 100,
    }
    session = session_with({"total": 4, "items": [card]})
    result = asyncio.run(list_weaving_cards(session, "tenant-A", 2, 2))
    assert result == {
        "items": [card], "total": 4, "page": 2, "page_size": 2, "has_more": False
    }
    params = session.execute.call_args.args[1]
    assert params == {"tenant_id": "tenant-A", "page_size": 2, "offset": 2}
    sql = str(session.execute.call_args.args[0])
    assert "stg.stg_raw_x_zhizaozhizhougongyika" in sql
    assert "LEFT JOIN public.xinlan_weaving_card_efficiency" in sql


@pytest.mark.parametrize("page,page_size", [(0, 50), (1, 0), (1, 201)])
def test_list_weaving_cards_rejects_invalid_pages(page, page_size):
    session = session_with({})
    with pytest.raises(ValueError):
        asyncio.run(list_weaving_cards(session, "tenant-A", page, page_size))
    session.execute.assert_not_called()


def test_save_efficiency_is_tenant_scoped_and_does_not_update_staging():
    session = session_with({"source_card_id": "00017", "efficiency_percent": Decimal("85.50")})
    result = asyncio.run(
        save_weaving_card_efficiency(session, "tenant-A", "00017", Decimal("85.50"))
    )
    assert result == {"id": "00017", "efficiency_percent": Decimal("85.50")}
    sql, params = session.execute.call_args.args
    assert params == {
        "tenant_id": "tenant-A", "source_card_id": "00017", "efficiency_percent": Decimal("85.50")
    }
    assert "INSERT INTO public.xinlan_weaving_card_efficiency" in str(sql)
    assert "UPDATE public.xinlan_weaving_card_efficiency" not in str(sql)
    assert "UPDATE stg." not in str(sql)
    session.commit.assert_awaited_once()


def test_weaving_card_http_routes_validate_inputs_and_use_authenticated_tenant():
    session = session_with({"total": 0, "items": []})
    app = FastAPI()
    app.include_router(ProductionBatchRouter)
    routes = {route.path: route for route in ProductionBatchRouter.routes}
    query_permission = next(
        dependency.call
        for dependency in routes["/production-batches/weaving-cards"].dependant.dependencies
        if type(dependency.call).__name__ == "AuthPermission"
    )
    update_permission = next(
        dependency.call
        for dependency in routes["/production-batches/weaving-cards/{source_id}/efficiency"]
        .dependant.dependencies
        if type(dependency.call).__name__ == "AuthPermission"
    )
    assert query_permission.permissions == ["module_xinlan:resource_mapping:query"]
    assert update_permission.permissions == ["module_xinlan:resource_mapping:update"]
    app.dependency_overrides[db_getter] = lambda: session
    app.dependency_overrides[query_permission] = lambda: SimpleNamespace(tenant_id="tenant-auth")
    app.dependency_overrides[update_permission] = lambda: SimpleNamespace(tenant_id="tenant-auth")
    client = TestClient(app)
    for query in ["page=0", "page_size=0", "page_size=201"]:
        assert client.get("/production-batches/weaving-cards?" + query).status_code == 422
    assert client.put(
        "/production-batches/weaving-cards/00017/efficiency", json={"efficiency_percent": 121}
    ).status_code == 422
    assert client.put(
        "/production-batches/weaving-cards/00017/efficiency",
        json={"efficiency_percent": 120.01},
    ).status_code == 422
    response = client.get("/production-batches/weaving-cards")
    assert response.status_code == 200
    assert session.execute.call_args.args[1]["tenant_id"] == "tenant-auth"
