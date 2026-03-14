"""
字典管理模块测试用例
测试路径：backend/app/api/v1/module_system/dict/controller.py
"""
import pytest
from httpx import AsyncClient

from tests.utils import TestDataFactory


class TestDictManagement:
    """字典管理模块测试类"""
    
    @pytest.mark.asyncio
    async def test_get_dict_list(self, client: AsyncClient, auth_headers: dict):
        """测试获取字典列表"""
        response = await client.get(
            "/api/v1/system/dict/list",
            headers=auth_headers,
            params={
                "page": 1,
                "size": 10,
                "label": "",
                "status": None
            }
        )
        assert response.status_code == 200
        data = response.json()
        assert data["code"] == 200
        assert "list" in data["data"]
        assert "total" in data["data"]
    
    @pytest.mark.asyncio
    async def test_get_dict_detail(self, client: AsyncClient, auth_headers: dict):
        """测试获取字典详情"""
        dict_data = TestDataFactory.create_dict_data()
        create_response = await client.post(
            "/api/v1/system/dict/create",
            headers=auth_headers,
            json=dict_data
        )
        
        if create_response.status_code == 200:
            dict_id = create_response.json()["data"]["id"]
            detail_response = await client.get(
                f"/api/v1/system/dict/{dict_id}",
                headers=auth_headers
            )
            
            assert detail_response.status_code == 200
            data = detail_response.json()
            assert data["code"] == 200
            assert data["data"]["id"] == dict_id
    
    @pytest.mark.asyncio
    async def test_create_dict(self, client: AsyncClient, auth_headers: dict):
        """测试创建字典"""
        dict_data = TestDataFactory.create_dict_data()
        response = await client.post(
            "/api/v1/system/dict/create",
            headers=auth_headers,
            json=dict_data
        )
        
        assert response.status_code == 200
        data = response.json()
        assert data["code"] == 200
        assert "id" in data["data"]
    
    @pytest.mark.asyncio
    async def test_update_dict(self, client: AsyncClient, auth_headers: dict):
        """测试更新字典"""
        dict_data = TestDataFactory.create_dict_data()
        create_response = await client.post(
            "/api/v1/system/dict/create",
            headers=auth_headers,
            json=dict_data
        )
        
        if create_response.status_code == 200:
            dict_id = create_response.json()["data"]["id"]
            update_data = {
                "label": f"updated_label_{dict_id}",
                "value": f"updated_value_{dict_id}",
                "status": 0
            }
            
            update_response = await client.put(
                f"/api/v1/system/dict/{dict_id}",
                headers=auth_headers,
                json=update_data
            )
            
            assert update_response.status_code == 200
            data = update_response.json()
            assert data["code"] == 200
    
    @pytest.mark.asyncio
    async def test_delete_dict(self, client: AsyncClient, auth_headers: dict):
        """测试删除字典"""
        dict_data = TestDataFactory.create_dict_data()
        create_response = await client.post(
            "/api/v1/system/dict/create",
            headers=auth_headers,
            json=dict_data
        )
        
        if create_response.status_code == 200:
            dict_id = create_response.json()["data"]["id"]
            delete_response = await client.delete(
                f"/api/v1/system/dict/{dict_id}",
                headers=auth_headers
            )
            
            assert delete_response.status_code == 200
            data = delete_response.json()
            assert data["code"] == 200
    
    @pytest.mark.asyncio
    async def test_change_dict_status(self, client: AsyncClient, auth_headers: dict):
        """测试修改字典状态"""
        dict_data = TestDataFactory.create_dict_data()
        create_response = await client.post(
            "/api/v1/system/dict/create",
            headers=auth_headers,
            json=dict_data
        )
        
        if create_response.status_code == 200:
            dict_id = create_response.json()["data"]["id"]
            status_response = await client.put(
                f"/api/v1/system/dict/{dict_id}/status",
                headers=auth_headers,
                json={"status": 0}
            )
            
            assert status_response.status_code == 200
            data = status_response.json()
            assert data["code"] == 200
