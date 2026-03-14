"""
系统模块其他接口测试用例集合
包括：通知、日志、岗位、参数、认证等模块
"""
import pytest
from httpx import AsyncClient

from tests.utils import TestDataFactory


class TestNoticeManagement:
    """通知管理模块测试类"""
    
    @pytest.mark.asyncio
    async def test_get_notice_list(self, client: AsyncClient, auth_headers: dict):
        """测试获取通知列表"""
        response = await client.get(
            "/api/v1/system/notice/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_create_notice(self, client: AsyncClient, auth_headers: dict):
        """测试创建通知"""
        notice_data = TestDataFactory.create_notice_data()
        response = await client.post(
            "/api/v1/system/notice/create",
            headers=auth_headers,
            json=notice_data
        )
        assert response.status_code == 200


class TestLogManagement:
    """日志管理模块测试类"""
    
    @pytest.mark.asyncio
    async def test_get_operation_log_list(self, client: AsyncClient, auth_headers: dict):
        """测试获取操作日志列表"""
        response = await client.get(
            "/api/v1/system/log/operation/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_get_login_log_list(self, client: AsyncClient, auth_headers: dict):
        """测试获取登录日志列表"""
        response = await client.get(
            "/api/v1/system/log/login/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200


class TestPositionManagement:
    """岗位管理模块测试类"""
    
    @pytest.mark.asyncio
    async def test_get_position_list(self, client: AsyncClient, auth_headers: dict):
        """测试获取岗位列表"""
        response = await client.get(
            "/api/v1/system/position/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_create_position(self, client: AsyncClient, auth_headers: dict):
        """测试创建岗位"""
        position_data = {
            "name": f"position_{TestDataFactory.generate_random_string(6)}",
            "code": f"pos_{TestDataFactory.generate_random_string(6)}",
            "status": 1
        }
        response = await client.post(
            "/api/v1/system/position/create",
            headers=auth_headers,
            json=position_data
        )
        assert response.status_code == 200


class TestParamsManagement:
    """参数管理模块测试类"""
    
    @pytest.mark.asyncio
    async def test_get_params_list(self, client: AsyncClient, auth_headers: dict):
        """测试获取参数列表"""
        response = await client.get(
            "/api/v1/system/params/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_create_params(self, client: AsyncClient, auth_headers: dict):
        """测试创建参数"""
        params_data = {
            "name": f"param_{TestDataFactory.generate_random_string(6)}",
            "value": TestDataFactory.generate_random_string(10),
            "status": 1
        }
        response = await client.post(
            "/api/v1/system/params/create",
            headers=auth_headers,
            json=params_data
        )
        assert response.status_code == 200


class TestAuth:
    """认证模块测试类"""
    
    @pytest.mark.asyncio
    async def test_login(self, client: AsyncClient):
        """测试登录接口"""
        login_data = {
            "username": "admin",
            "password": "admin123"
        }
        response = await client.post(
            "/api/v1/system/auth/login",
            json=login_data
        )
        # 登录可能成功或失败，取决于数据库中是否有该用户
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_logout(self, client: AsyncClient, auth_headers: dict):
        """测试登出接口"""
        response = await client.post(
            "/api/v1/system/auth/logout",
            headers=auth_headers
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_get_current_user_info(self, client: AsyncClient, auth_headers: dict):
        """测试获取当前用户信息"""
        response = await client.get(
            "/api/v1/system/auth/userinfo",
            headers=auth_headers
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_refresh_token(self, client: AsyncClient, auth_headers: dict):
        """测试刷新 token"""
        response = await client.post(
            "/api/v1/system/auth/refresh",
            headers=auth_headers
        )
        assert response.status_code == 200
