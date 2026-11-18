import json
import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url

# 导入 main 模块，确保路径正确
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from main import create_app

# 创建测试客户端
app = create_app()


@pytest.fixture(scope="module")
def test_client():
    with TestClient(app) as client:
        yield client


@pytest.fixture(scope="session")
def node_red_migration_sql():
    path = Path(__file__).resolve().parents[2] / "node_red_aps_safe_migration/flows_latest_fixed.json"
    flow = json.loads(path.read_text(encoding="utf-8"))
    templates = [node["template"] for node in flow if "-- >>> 21_load_public.sql" in node.get("template", "")]
    assert len(templates) == 1
    return templates[0]


@pytest.fixture
def node_red_test_dsn():
    url = os.getenv("XINLAN_TEST_DB_URL")
    if not url:
        pytest.skip("requires explicit PostgreSQL test URL")
    return make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)
