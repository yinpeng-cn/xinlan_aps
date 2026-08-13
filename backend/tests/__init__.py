"""
Pytest 配置文件
提供全局的 fixtures 和钩子函数
"""
import asyncio
from typing import AsyncGenerator, Generator

import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient


@pytest.fixture(scope="session")
def event_loop() -> Generator:
    """创建事件循环"""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
async def db_session():
    """创建测试数据库会话"""
    from app.core.database import async_db_session
    async with async_db_session() as session:
        yield session


@pytest.fixture
async def client() -> AsyncGenerator:
    """创建异步 HTTP 客户端"""
    from main import create_app
    app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test"
    ) as ac:
        yield ac


@pytest.fixture
def sync_client() -> Generator:
    """创建同步 HTTP 客户端 (用于某些需要同步客户端的测试)"""
    from main import create_app
    app = create_app()
    with TestClient(app=app) as tc:
        yield tc


@pytest.fixture
async def auth_token(client: AsyncClient) -> str:
    """
    获取认证 token
    
    使用默认管理员账号登录获取 token
    如果登录失败则返回空字符串
    """
    try:
        # 尝试使用默认管理员账号登录
        login_data = {
            "username": "admin",
            "password": "123456"
        }
        response = await client.post(
            "/api/v1/system/auth/login",
            data=login_data
        )
        
        if response.status_code == 200:
            data = response.json()
            if data.get("success") is True and "data" in data:
                token = data["data"].get("access_token", "")
                return token
    except Exception as e:
        print(f"\n获取 token 失败：{e}")
        print("提示：请确保数据库中存在 admin 用户或修改 conftest.py 中的登录凭据\n")
    
    return ""


@pytest.fixture
async def auth_headers(auth_token: str) -> dict:
    """
    获取认证请求头
    
    如果 token 存在则返回带 Bearer Token 的请求头
    否则返回空的请求头 (用于测试无需认证的接口)
    """
    if auth_token:
        return {"Authorization": f"Bearer {auth_token}"}
    return {}


@pytest.fixture
async def authenticated_client(client: AsyncClient, auth_headers: dict):
    """
    已认证的客户端
    
    用法:
    @pytest.mark.asyncio
    async def test_api(authenticated_client: AsyncClient):
        response = await authenticated_client.get("/api/protected")
    """
    # 将 auth_headers 附加到 client
    # 注意：这里只是返回 client，实际使用时需要手动添加 headers
    return client


# 注册自定义 markers
def pytest_configure(config):
    """配置 pytest markers"""
    config.addinivalue_line("markers", "slow: marks tests as slow")
    config.addinivalue_line("markers", "integration: marks tests as integration tests")
    config.addinivalue_line("markers", "unit: marks tests as unit tests")
    config.addinivalue_line("markers", "e2e: marks tests as end-to-end tests")


# 自动标记所有异步测试
pytest_plugins = ("pytest_asyncio",)
