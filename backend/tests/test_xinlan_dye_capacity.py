import asyncio
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.core.dependencies import db_getter
from app.plugin.module_xinlan.production_batch.controller import (
    DyeSpeedSchema,
    ProductionBatchRouter,
    save_dye_speed_controller,
)
from app.plugin.module_xinlan.production_batch.dye_capacity import (
    list_dye_capacity,
    load_dye_rates,
    save_dye_efficiency,
    save_dye_speed,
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
        "machine": "R-01",
        "speed": 35,
        "speed_at": None,
        "speed_time_status": "missing",
        "theoretical_capacity": 50400,
        "effective_capacity": 40320,
        "capacity_status": "available",
        "capacity_unit": "米/日",
        "speed_unit": "米/分钟",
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
    assert "ORDER BY speed_at DESC NULLS LAST" in sql_text
    assert "PARTITION BY dye_type, machine" in sql_text
    assert "xinlan_dye_capacity_efficiency" not in sql_text
    assert "COALESCE(w.efficiency_percent, 100) / 100" in sql_text
    assert "w.tenant_id = :tenant_id AND w.id = m.workshop_id" in sql_text
    assert "effective_speeds AS" in sql_text
    assert "dye_machines AS" in sql_text
    assert "dye_keys AS" in sql_text
    assert "public.xinlan_dye_speed_override WHERE tenant_id = :tenant_id" in sql_text
    assert "WHEN s.current_speed IS NULL AND NOT s.has_erp_speed THEN 'not_set'" in sql_text
    assert "WHEN s.manual THEN '人工维护'" in sql_text


def test_dye_capacity_uses_piece_actual_time_only_when_source_column_exists():
    session = list_session(True, {"total": 1, "items": []})
    asyncio.run(list_dye_capacity(session, "tenant-A", 1, 50))
    sql = str(session.execute.call_args_list[1].args[0])
    assert "p.shuranshijian AS speed_at" in sql
    assert "false AS has_actual_time_source" not in sql
    assert "count(speed_at) OVER machine_history" in sql
    assert "timed_count > 0 OR min_speed = max_speed" in sql
    assert "WHERE scope_rank = 1" in sql


def test_dye_rates_use_tenant_effective_manual_speeds_grouped_by_type_and_machine():
    schema, data = Mock(), Mock()
    schema.scalar_one.return_value = True
    data.mappings.return_value.all.return_value = [
        {"dye_type": "片染", "machine": "P1", "current_speed": Decimal("28")},
        {"dye_type": "束染", "machine": "P1", "current_speed": Decimal("30")},
    ]
    session = SimpleNamespace(execute=AsyncMock(side_effect=[schema, data]))
    assert asyncio.run(load_dye_rates(session, "tenant-A", {"片染", "束染"})) == {
        "片染": {"P1": Decimal("28")},
        "束染": {"P1": Decimal("30")},
    }
    query, params = session.execute.call_args.args
    assert "effective_speeds WHERE" in str(query)
    query_text = str(query)
    assert "dye_machines AS" in query_text
    assert "FROM public.xinlan_machine m" in query_text
    assert "m.tenant_id = :tenant_id" in query_text
    assert "upper(trim(m.machine_type)) = 'DYEING'" in query_text
    assert "dye_keys AS" in query_text
    assert "SELECT dye_type, machine FROM latest_speeds" in query_text
    assert "SELECT dye_type, machine FROM overrides" in query_text
    assert "LEFT JOIN latest_speeds s USING (dye_type, machine)" in query_text
    assert "LEFT JOIN overrides o USING (dye_type, machine)" in query_text
    assert "xinlan_dye_speed_override WHERE tenant_id = :tenant_id" in str(query)
    assert "COALESCE(o.speed, s.current_speed) AS current_speed" in query_text
    assert "current_speed > 0" in str(query)
    assert "product_id" not in str(query)
    assert "efficiency" not in str(query)
    assert params == {"tenant_id": "tenant-A", "dye_types": ["束染", "片染"]}


def test_dye_capacity_returns_manual_source_for_effective_speed():
    item = {
        "dye_type": "片染", "machine": "P1", "speed": Decimal("31.250"),
        "speed_at": None, "source": "人工维护",
    }
    session = list_session(False, {"total": 1, "items": [item]})

    result = asyncio.run(list_dye_capacity(session, "tenant-A", 1, 50))

    assert result["items"] == [item]
    sql = str(session.execute.call_args_list[1].args[0])
    assert "WHEN s.manual THEN '人工维护'" in sql
    assert "COALESCE(o.speed, s.current_speed) AS current_speed" in sql


def test_dye_capacity_exposes_unset_speed_for_tenant_registry_machine():
    item = {
        "dye_type": "片染", "machine": "P1", "speed": None,
        "speed_at": None, "speed_time_status": "not_set",
        "capacity_status": "not_set", "source": "设备台账",
    }
    session = list_session(False, {"total": 1, "items": [item]})

    result = asyncio.run(list_dye_capacity(session, "tenant-A", 1, 50))

    assert result["items"] == [item]
    sql = str(session.execute.call_args_list[1].args[0])
    assert "FROM public.xinlan_machine m" in sql
    assert "m.tenant_id = :tenant_id" in sql
    assert "UNION\n    SELECT dye_type, machine FROM latest_speeds" in sql
    assert "UNION\n    SELECT dye_type, machine FROM overrides" in sql
    assert "WHEN s.current_speed IS NULL AND NOT s.has_erp_speed THEN 'not_set'" in sql
    assert "WHEN NOT s.has_erp_speed THEN '设备台账'" in sql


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


def test_dye_speed_can_be_saved_for_unset_machine_and_is_tenant_scoped():
    result = Mock()
    result.mappings.return_value.one_or_none.return_value = {
        "dye_type": "片染", "machine": "R-01", "speed": Decimal("35.125"),
    }
    session = SimpleNamespace(execute=AsyncMock(return_value=result), commit=AsyncMock())

    saved = asyncio.run(save_dye_speed(
        session, "tenant-A", "片染", " r-01 ", Decimal("35.125")
    ))

    assert saved == {"dye_type": "片染", "machine": "R-01", "speed": Decimal("35.125")}
    sql, params = session.execute.call_args.args
    sql_text = str(sql)
    assert "FROM public.xinlan_dye_speed_override WHERE tenant_id = :tenant_id" in sql_text
    assert "FROM public.xinlan_machine m" in sql_text
    assert "m.tenant_id = :tenant_id" in sql_text
    assert "upper(trim(m.machine_type)) = 'DYEING'" in sql_text
    assert "UNION\n    SELECT dye_type, machine FROM overrides" in sql_text
    assert "SELECT :tenant_id, dye_type, machine, :speed" in sql_text
    assert "FROM effective_speeds" in sql_text
    assert "WHERE dye_type = :dye_type AND machine = :machine" in sql_text
    assert "ON CONFLICT (tenant_id, dye_type, machine_code) DO UPDATE" in sql_text
    assert params == {
        "tenant_id": "tenant-A", "dye_type": "片染", "machine": "R-01",
        "speed": Decimal("35.125"),
    }
    session.commit.assert_awaited_once()


def test_effective_speed_keeps_erp_history_and_tenant_override_when_history_rolls_off():
    schema, data = Mock(), Mock()
    schema.scalar_one.return_value = True
    data.mappings.return_value.all.return_value = [
        {"dye_type": "片染", "machine": "P1", "current_speed": Decimal("33.5")},
        {"dye_type": "束染", "machine": "P2", "current_speed": Decimal("30")},
    ]
    session = SimpleNamespace(execute=AsyncMock(side_effect=[schema, data]))

    assert asyncio.run(load_dye_rates(session, "tenant-A", {"片染", "束染"})) == {
        "片染": {"P1": Decimal("33.5")},
        "束染": {"P2": Decimal("30")},
    }
    sql = str(session.execute.call_args.args[0])
    assert "latest_speeds AS" in sql
    assert "overrides AS" in sql
    assert "FROM public.xinlan_dye_speed_override WHERE tenant_id = :tenant_id" in sql
    assert "UNION\n    SELECT dye_type, machine FROM latest_speeds" in sql
    assert "UNION\n    SELECT dye_type, machine FROM overrides" in sql
    assert "COALESCE(o.speed, s.current_speed) AS current_speed" in sql
    # Manual data always wins, while ERP's latest speed remains the fallback.
    assert "LEFT JOIN latest_speeds s USING (dye_type, machine)" in sql
    assert "LEFT JOIN overrides o USING (dye_type, machine)" in sql
    params = session.execute.call_args.args[1]
    assert params == {"tenant_id": "tenant-A", "dye_types": ["束染", "片染"]}


def test_dye_speed_returns_none_without_committing_when_source_row_is_missing():
    result = Mock()
    result.mappings.return_value.one_or_none.return_value = None
    session = SimpleNamespace(execute=AsyncMock(return_value=result), commit=AsyncMock())

    saved = asyncio.run(save_dye_speed(
        session, "tenant-A", "片染", "R-404", Decimal("35.125")
    ))

    assert saved is None
    session.commit.assert_not_awaited()


def test_dye_speed_controller_returns_404_when_machine_row_is_missing():
    result = Mock()
    result.mappings.return_value.one_or_none.return_value = None
    session = SimpleNamespace(execute=AsyncMock(return_value=result), commit=AsyncMock())

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(save_dye_speed_controller(
            DyeSpeedSchema(dye_type="片染", machine="R-404", speed=Decimal("35.125")),
            session,
            SimpleNamespace(tenant_id="tenant-A"),
        ))

    assert exc_info.value.status_code == 404
    session.commit.assert_not_awaited()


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
    speed_put_permission = next(
        dependency.call
        for dependency in routes["/production-batches/dye-capacity/speed"].dependant.dependencies
        if type(dependency.call).__name__ == "AuthPermission"
    )
    assert get_permission.permissions == ["module_xinlan:resource_mapping:query"]
    assert put_permission.permissions == ["module_xinlan:resource_mapping:update"]
    assert speed_put_permission.permissions == ["module_xinlan:resource_mapping:update"]
    app.dependency_overrides[db_getter] = lambda: session

    def auth():
        return SimpleNamespace(tenant_id="tenant-auth")

    app.dependency_overrides[get_permission] = auth
    app.dependency_overrides[put_permission] = auth
    app.dependency_overrides[speed_put_permission] = auth
    client = TestClient(app)
    for query in ["page=0", "page_size=0", "page_size=201"]:
        assert client.get("/production-batches/dye-capacity?" + query).status_code == 422
    assert client.put(
        "/production-batches/dye-capacity/efficiency",
        json={"dye_type": "片染", "product": "P", "machine": "M", "efficiency_percent": 121},
    ).status_code == 422
    for speed in [0, "1000000000.000", "35.1234"]:
        assert client.put(
            "/production-batches/dye-capacity/speed",
            json={"dye_type": "片染", "machine": "R-01", "speed": speed},
        ).status_code == 422
    response = client.get("/production-batches/dye-capacity")
    assert response.status_code == 200
    assert session.execute.call_args.args[1] == {"tenant_id": "tenant-auth", "page_size": 50, "offset": 0}
