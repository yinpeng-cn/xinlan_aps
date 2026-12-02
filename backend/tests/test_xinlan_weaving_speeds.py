import asyncio
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.dependencies import db_getter
from app.plugin.module_xinlan.production_batch.controller import ProductionBatchRouter
from app.plugin.module_xinlan.production_batch.weaving_speeds import (
    WEAVING_SPEED_CTE, _LIST_SQL, _UPSERT_SQL, load_weaving_speeds, save_weaving_speed,
)


def make_session(row):
    result = Mock()
    result.mappings.return_value.one.return_value = row
    result.mappings.return_value.all.return_value = row if isinstance(row, list) else []
    return SimpleNamespace(execute=AsyncMock(return_value=result), commit=AsyncMock())


def test_load_skips_unknown_speeds_and_save_trims_names():
    session = make_session([{"workshop": "三分厂", "beam_type": "A", "speed": Decimal("560")},
                            {"workshop": "三分厂", "beam_type": "B", "speed": None}])
    assert asyncio.run(load_weaving_speeds(session, "t1")) == {("三分厂", "A"): Decimal("560")}
    session = make_session({"workshop": "三分厂", "beam_type": "A", "speed": Decimal("500")})
    asyncio.run(save_weaving_speed(session, "t1", " 三分厂 ", " A ", Decimal("500")))
    assert session.execute.call_args.args[1] == {
        "tenant_id": "t1", "workshop": "三分厂", "beam_type": "A", "speed": Decimal("500")}
    session.commit.assert_awaited_once()


def test_speed_routes_validate_and_scope_tenant():
    app = FastAPI()
    app.include_router(ProductionBatchRouter)
    routes = [r for r in ProductionBatchRouter.routes if r.path == "/production-batches/weaving-speeds"]
    session = make_session({"total": 0, "items": []})
    app.dependency_overrides[db_getter] = lambda: session
    for route in routes:
        permission = next(d.call for d in route.dependant.dependencies if type(d.call).__name__ == "AuthPermission")
        app.dependency_overrides[permission] = lambda: SimpleNamespace(tenant_id="tenant-A")
    client = TestClient(app)
    assert client.get("/production-batches/weaving-speeds?page=0").status_code == 422
    assert client.put("/production-batches/weaving-speeds", json={"workshop": "A", "beam_type": "B", "speed": 0}).status_code == 422
    assert client.put("/production-batches/weaving-speeds", json={"workshop": " ", "beam_type": "B", "speed": 500}).status_code == 422
    assert client.get("/production-batches/weaving-speeds").status_code == 200
    assert session.execute.call_args.args[1]["tenant_id"] == "tenant-A"


def test_real_postgres_modes_and_overrides(node_red_test_dsn):
    sql = (WEAVING_SPEED_CTE.replace("stg.stg_raw_x_zhizaozhizhougongyika", "pg_temp.speed_cards")
           .replace("public.xinlan_weaving_speed_override", "pg_temp.speed_overrides")
           .replace(":tenant_id", "%(tenant_id)s"))
    with psycopg.connect(node_red_test_dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE TEMP TABLE speed_cards (zhizaodanwei text, zhizhoulei text, chesu text)")
            cur.execute("CREATE TEMP TABLE speed_overrides (tenant_id text, workshop text, beam_type text, speed numeric)")
            cur.executemany("INSERT INTO speed_cards VALUES (%s,%s,%s)", [
                (" 三分厂 ", " A ", "560"), ("三分厂", "A", "600"),
                ("三分厂", "A", "600"),
                ("三分厂", "A", "未知"), ("三分厂", "A", "0"),
                ("三分厂", "B", ""), ("三分厂", "B", None),
                ("三分厂", "C", "560"), ("三分厂", "C", "600"),
            ])
            cur.execute("INSERT INTO speed_overrides VALUES ('t2', '三分厂', 'A', 700)")
            cur.execute(sql + " SELECT workshop, beam_type, speed FROM weaving_speeds ORDER BY beam_type", {"tenant_id": "t1"})
            assert cur.fetchall() == [("三分厂", "A", Decimal("600")), ("三分厂", "B", None),
                                      ("三分厂", "C", Decimal("560"))]
            cur.execute(sql + " SELECT workshop, beam_type, speed FROM weaving_speeds ORDER BY beam_type", {"tenant_id": "t2"})
            assert cur.fetchall() == [("三分厂", "A", Decimal("700")), ("三分厂", "B", None),
                                      ("三分厂", "C", Decimal("560"))]


def test_real_postgres_speed_config_lists_unset_workshop_and_beam_pairs(node_red_test_dsn):
    def for_temp_tables(query):
        return (str(query).replace("stg.stg_raw_x_zhizaozhizhougongyika", "pg_temp.speed_cards")
                .replace("public.xinlan_", "pg_temp.xinlan_").replace("%", "%%")
                .replace(":tenant_id", "%(tenant_id)s").replace(":page_size", "%(page_size)s")
                .replace(":offset", "%(offset)s").replace(":workshop", "%(workshop)s")
                .replace(":beam_type", "%(beam_type)s").replace(":speed", "%(speed)s"))

    params = {"tenant_id": "t1", "page_size": 50, "offset": 0}
    with psycopg.connect(node_red_test_dsn) as conn, conn.cursor() as cur:
        cur.execute("""
            CREATE TEMP TABLE speed_cards (zhizaodanwei text, zhizhoulei text, chesu text);
            CREATE TEMP TABLE xinlan_workshop
                (tenant_id text, workshop_name text, workshop_type text, workshop_code text);
            CREATE TEMP TABLE xinlan_beam (tenant_id text, beam_type text);
            CREATE TEMP TABLE xinlan_weaving_speed_override (
                tenant_id text, workshop text, beam_type text, speed numeric, updated_at timestamptz,
                PRIMARY KEY (tenant_id, workshop, beam_type)
            );
            INSERT INTO speed_cards VALUES ('三分厂', '必佳乐新', '600');
            INSERT INTO xinlan_workshop VALUES ('t1', '织造 一分厂', 'WEAVING', 'WS-WV-01'),
                ('t1', '织造三分厂', 'WEAVING', 'WS-WV-03'),
                ('t2', '织造其他分厂', 'WEAVING', 'WS-WV-04');
            INSERT INTO xinlan_beam VALUES ('t1', '必佳乐'), ('t2', '其他轴型');
        """)
        query = for_temp_tables(_LIST_SQL)
        cur.execute(query, params)
        total, rows = cur.fetchone()
        assert total == 4
        assert {(r["workshop"], r["beam_type"]): r["speed"] for r in rows} == {
            ("一分厂", "必佳乐"): None, ("一分厂", "必佳乐新"): None,
            ("三分厂", "必佳乐"): None, ("三分厂", "必佳乐新"): 600,
        }
        cur.execute(for_temp_tables(_UPSERT_SQL), params | {
            "workshop": "一分厂", "beam_type": "必佳乐", "speed": 520,
        })
        cur.execute(query, params)
        total, rows = cur.fetchone()
        assert total == 4
        assert next(r["speed"] for r in rows if r["workshop"] == "一分厂" and r["beam_type"] == "必佳乐") == 520
