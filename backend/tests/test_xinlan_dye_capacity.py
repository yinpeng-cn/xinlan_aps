import asyncio
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.dependencies import db_getter
from app.plugin.module_xinlan.production_batch.controller import ProductionBatchRouter
from app.plugin.module_xinlan.production_batch.dye_capacity import (
    list_dye_capacity,
    load_dye_rates,
    save_dye_efficiency,
)


def session_with(row):
    result = Mock()
    result.mappings.return_value.one.return_value = row
    return SimpleNamespace(execute=AsyncMock(return_value=result), commit=AsyncMock())


def list_session(has_piece_time, row):
    schema_result = Mock()
    schema_result.scalar_one.return_value = has_piece_time
    data_result = Mock()
    data_result.mappings.return_value.one.return_value = row
    return SimpleNamespace(
        execute=AsyncMock(side_effect=[schema_result, data_result]), commit=AsyncMock()
    )


def test_dye_capacity_paging_keeps_missing_piece_time_explicit():
    item = {
        "dye_type": "片染",
        "product": "000123",
        "machine": "R-01",
        "speed": "35",
        "speed_at": None,
        "speed_time_status": "missing",
        "theoretical_capacity": 50400,
        "effective_capacity": 50400,
        "capacity_status": "available",
        "capacity_unit": "米/日",
        "speed_unit": "米/分钟",
        "efficiency_percent": 100,
        "source_id": "PLAN-01",
        "source": "片染计划（实际上机时间列未同步）",
    }
    session = list_session(False, {"total": 15, "items": [item]})
    result = asyncio.run(list_dye_capacity(session, "tenant-A", 2, 10))
    assert result == {
        "items": [item], "total": 15, "page": 2, "page_size": 10, "has_more": False
    }
    assert session.execute.await_count == 2
    _, params = session.execute.call_args.args
    assert params == {"tenant_id": "tenant-A", "page_size": 10, "offset": 10}
    sql_text = str(session.execute.call_args_list[1].args[0])
    assert "stg.stg_raw_x_craft_pianranplan" in sql_text
    assert "NULL::timestamp AS speed_at" in sql_text
    assert "p.jihuashijian" not in sql_text
    assert "stg.stg_raw_x_craft_shuranplan" in sql_text
    assert "p.shuranshijian AS speed_at" in sql_text
    assert "ORDER BY s.speed_at DESC NULLS LAST" in sql_text


def test_dye_capacity_uses_piece_actual_time_only_when_source_column_exists():
    session = list_session(True, {"total": 1, "items": []})
    asyncio.run(list_dye_capacity(session, "tenant-A", 1, 50))
    sql = str(session.execute.call_args_list[1].args[0])
    assert "p.shuranshijian AS speed_at" in sql
    assert "false AS has_actual_time_source" not in sql
    assert "count(s.speed_at) OVER" in sql
    assert "WHERE timed_count = 0 OR scope_rank = 1" in sql


def test_dye_rate_uses_actual_time_and_rejects_ambiguous_untimed_records():
    def source(machine, speed, efficiency, time=None):
        return {
            "dye_type": "片染", "product_id": 3, "machine_code": machine,
            "speed_m_per_min": Decimal(speed), "efficiency_percent": Decimal(efficiency),
            "speed_at": time,
        }

    schema, data = Mock(), Mock()
    schema.scalar_one.return_value = True
    data.mappings.return_value.all.return_value = [
        source("P1", "28", "80", "2026-12-02"),
        source("P1", "32", "100", "2026-12-01"),
        source("P1", "99", "100"),
        source("P2", "30", "100"),
        source("P2", "30", "100"),
        source("P3", "25", "100"),
        source("P3", "30", "100"),
    ]
    session = SimpleNamespace(execute=AsyncMock(side_effect=[schema, data]))
    assert asyncio.run(load_dye_rates(session, "tenant-A", {3}, {"片染"})) == {
        "片染": {(3, "P1"): Decimal("22.4"), (3, "P2"): Decimal("30")}
    }


@pytest.mark.parametrize("page,page_size", [(0, 50), (1, 0), (1, 201)])
def test_dye_capacity_rejects_invalid_page_bounds(page, page_size):
    session = session_with({})
    with pytest.raises(ValueError):
        asyncio.run(list_dye_capacity(session, "tenant-A", page, page_size))
    session.execute.assert_not_called()


def test_dye_efficiency_is_persisted_by_tenant_and_composite_scope():
    session = session_with({
        "dye_type": "束染",
        "product_code": "000123",
        "machine_code": "R-01",
        "efficiency_percent": Decimal("87.50"),
    })
    result = asyncio.run(
        save_dye_efficiency(
            session, "tenant-A", "束染", "000123", "R-01", Decimal("87.50")
        )
    )
    assert result == {
        "dye_type": "束染",
        "product": "000123",
        "machine": "R-01",
        "efficiency_percent": Decimal("87.50"),
    }
    sql, params = session.execute.call_args.args
    assert "ON CONFLICT (tenant_id, dye_type, product_code, machine_code)" in str(sql)
    assert params == {
        "tenant_id": "tenant-A",
        "dye_type": "束染",
        "product": "000123",
        "machine": "R-01",
        "efficiency_percent": Decimal("87.50"),
    }
    session.commit.assert_awaited_once()


def test_dye_efficiency_rejects_invalid_values():
    session = session_with({})
    with pytest.raises(ValueError):
        asyncio.run(save_dye_efficiency(
            session, "tenant-A", "invalid", "P", "M", Decimal("100")
        ))
    with pytest.raises(ValueError):
        asyncio.run(save_dye_efficiency(
            session, "tenant-A", "片染", "P", "M", Decimal("120.01")
        ))
    session.execute.assert_not_called()


def test_dye_capacity_routes_enforce_read_and_write_permissions_and_validation():
    session = session_with({"total": 0, "items": []})
    app = FastAPI()
    app.include_router(ProductionBatchRouter)
    routes = {route.path: route for route in ProductionBatchRouter.routes}
    get_permission = next(
        dependency.call
        for dependency in routes["/production-batches/dye-capacity"].dependant.dependencies
        if type(dependency.call).__name__ == "AuthPermission"
    )
    put_permission = next(
        dependency.call
        for dependency in routes["/production-batches/dye-capacity/efficiency"]
        .dependant.dependencies
        if type(dependency.call).__name__ == "AuthPermission"
    )
    assert get_permission.permissions == ["module_xinlan:resource_mapping:query"]
    assert put_permission.permissions == ["module_xinlan:resource_mapping:update"]
    app.dependency_overrides[db_getter] = lambda: session

    def auth():
        return SimpleNamespace(tenant_id="tenant-auth")

    app.dependency_overrides[get_permission] = auth
    app.dependency_overrides[put_permission] = auth
    client = TestClient(app)
    for query in ["page=0", "page_size=0", "page_size=201"]:
        assert client.get("/production-batches/dye-capacity?" + query).status_code == 422
    assert client.put(
        "/production-batches/dye-capacity/efficiency",
        json={"dye_type": "片染", "product": "P", "machine": "M", "efficiency_percent": 121},
    ).status_code == 422
    response = client.get("/production-batches/dye-capacity")
    assert response.status_code == 200
    assert session.execute.call_args.args[1]["tenant_id"] == "tenant-auth"
