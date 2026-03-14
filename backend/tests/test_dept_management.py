"""
部门管理模块测试用例
测试路径：backend/app/api/v1/module_system/dept/controller.py
"""
import pytest
from httpx import AsyncClient

from tests.utils import TestDataFactory


class TestDeptManagement:
    """部门管理模块测试类"""
    
    @pytest.mark.asyncio
    async def test_get_dept_tree(self, client: AsyncClient, auth_headers: dict):
        """测试获取部门树"""
        response = await client.get(
            "/api/v1/system/dept/tree",
            headers=auth_headers
        )
        assert response.status_code == 200
        data = response.json()
        assert data["code"] == 200
        assert isinstance(data["data"], list)
    
    @pytest.mark.asyncio
    async def test_get_dept_list(self, client: AsyncClient, auth_headers: dict):
        """测试获取部门列表"""
        response = await client.get(
            "/api/v1/system/dept/list",
            headers=auth_headers,
            params={
                "name": "",
                "status": None
            }
        )
        assert response.status_code == 200
        data = response.json()
        assert data["code"] == 200
        assert "list" in data["data"]
    
    @pytest.mark.asyncio
    async def test_get_dept_detail(self, client: AsyncClient, auth_headers: dict):
        """测试获取部门详情"""
        dept_data = TestDataFactory.create_dept_data()
        create_response = await client.post(
            "/api/v1/system/dept/create",
            headers=auth_headers,
            json=dept_data
        )
        
        if create_response.status_code == 200:
            dept_id = create_response.json()["data"]["id"]
            detail_response = await client.get(
                f"/api/v1/system/dept/{dept_id}",
                headers=auth_headers
            )
            
            assert detail_response.status_code == 200
            data = detail_response.json()
            assert data["code"] == 200
            assert data["data"]["id"] == dept_id
    
    @pytest.mark.asyncio
    async def test_create_dept(self, client: AsyncClient, auth_headers: dict):
        """测试创建部门"""
        dept_data = TestDataFactory.create_dept_data()
        response = await client.post(
            "/api/v1/system/dept/create",
            headers=auth_headers,
            json=dept_data
        )
        
        assert response.status_code == 200
        data = response.json()
        assert data["code"] == 200
        assert "id" in data["data"]
    
    @pytest.mark.asyncio
    async def test_update_dept(self, client: AsyncClient, auth_headers: dict):
        """测试更新部门"""
        dept_data = TestDataFactory.create_dept_data()
        create_response = await client.post(
            "/api/v1/system/dept/create",
            headers=auth_headers,
            json=dept_data
        )
        
        if create_response.status_code == 200:
            dept_id = create_response.json()["data"]["id"]
            update_data = {
                "name": f"updated_dept_{dept_id}",
                "description": "更新后的描述",
                "status": 0
            }
            
            update_response = await client.put(
                f"/api/v1/system/dept/{dept_id}",
                headers=auth_headers,
                json=update_data
            )
            
            assert update_response.status_code == 200
            data = update_response.json()
            assert data["code"] == 200
    
    @pytest.mark.asyncio
    async def test_delete_dept(self, client: AsyncClient, auth_headers: dict):
        """测试删除部门"""
        dept_data = TestDataFactory.create_dept_data()
        create_response = await client.post(
            "/api/v1/system/dept/create",
            headers=auth_headers,
            json=dept_data
        )
        
        if create_response.status_code == 200:
            dept_id = create_response.json()["data"]["id"]
            delete_response = await client.delete(
                f"/api/v1/system/dept/{dept_id}",
                headers=auth_headers
            )
            
            assert delete_response.status_code == 200
            data = delete_response.json()
            assert data["code"] == 200
    
    @pytest.mark.asyncio
    async def test_change_dept_status(self, client: AsyncClient, auth_headers: dict):
        """测试修改部门状态"""
        dept_data = TestDataFactory.create_dept_data()
        create_response = await client.post(
            "/api/v1/system/dept/create",
            headers=auth_headers,
            json=dept_data
        )
        
        if create_response.status_code == 200:
            dept_id = create_response.json()["data"]["id"]
            status_response = await client.put(
                f"/api/v1/system/dept/{dept_id}/status",
                headers=auth_headers,
                json={"status": 0}
            )
            
            assert status_response.status_code == 200
            data = status_response.json()
            assert data["code"] == 200
