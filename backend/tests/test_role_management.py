"""
角色管理模块测试用例
测试路径：backend/app/api/v1/module_system/role/controller.py
"""
import pytest
from httpx import AsyncClient

from tests.utils import TestDataFactory


class TestRoleManagement:
    """角色管理模块测试类"""
    
    @pytest.mark.asyncio
    async def test_get_role_list(self, client: AsyncClient, auth_headers: dict):
        """测试获取角色列表"""
        response = await client.get(
            "/api/v1/system/role/list",
            headers=auth_headers,
            params={
                "page": 1,
                "size": 10,
                "name": "",
                "status": None
            }
        )
        assert response.status_code == 200
        data = response.json()
        assert data["code"] == 200
        assert "list" in data["data"]
        assert "total" in data["data"]
    
    @pytest.mark.asyncio
    async def test_get_role_detail(self, client: AsyncClient, auth_headers: dict):
        """测试获取角色详情"""
        # 先创建一个角色
        role_data = TestDataFactory.create_role_data()
        create_response = await client.post(
            "/api/v1/system/role/create",
            headers=auth_headers,
            json=role_data
        )
        
        if create_response.status_code == 200:
            role_id = create_response.json()["data"]["id"]
            
            # 获取角色详情
            detail_response = await client.get(
                f"/api/v1/system/role/{role_id}",
                headers=auth_headers
            )
            
            assert detail_response.status_code == 200
            data = detail_response.json()
            assert data["code"] == 200
            assert data["data"]["id"] == role_id
    
    @pytest.mark.asyncio
    async def test_create_role(self, client: AsyncClient, auth_headers: dict):
        """测试创建角色"""
        role_data = TestDataFactory.create_role_data()
        
        response = await client.post(
            "/api/v1/system/role/create",
            headers=auth_headers,
            json=role_data
        )
        
        assert response.status_code == 200
        data = response.json()
        assert data["code"] == 200
        assert "id" in data["data"]
    
    @pytest.mark.asyncio
    async def test_update_role(self, client: AsyncClient, auth_headers: dict):
        """测试更新角色"""
        # 先创建一个角色
        role_data = TestDataFactory.create_role_data()
        create_response = await client.post(
            "/api/v1/system/role/create",
            headers=auth_headers,
            json=role_data
        )
        
        if create_response.status_code == 200:
            role_id = create_response.json()["data"]["id"]
            
            # 更新角色
            update_data = {
                "name": f"updated_role_{role_id}",
                "description": "更新后的描述",
                "status": 0
            }
            
            update_response = await client.put(
                f"/api/v1/system/role/{role_id}",
                headers=auth_headers,
                json=update_data
            )
            
            assert update_response.status_code == 200
            data = update_response.json()
            assert data["code"] == 200
    
    @pytest.mark.asyncio
    async def test_delete_role(self, client: AsyncClient, auth_headers: dict):
        """测试删除角色"""
        # 先创建一个角色
        role_data = TestDataFactory.create_role_data()
        create_response = await client.post(
            "/api/v1/system/role/create",
            headers=auth_headers,
            json=role_data
        )
        
        if create_response.status_code == 200:
            role_id = create_response.json()["data"]["id"]
            
            # 删除角色
            delete_response = await client.delete(
                f"/api/v1/system/role/{role_id}",
                headers=auth_headers
            )
            
            assert delete_response.status_code == 200
            data = delete_response.json()
            assert data["code"] == 200
    
    @pytest.mark.asyncio
    async def test_assign_menu_to_role(self, client: AsyncClient, auth_headers: dict):
        """测试给角色分配菜单权限"""
        # 先创建一个角色
        role_data = TestDataFactory.create_role_data()
        create_response = await client.post(
            "/api/v1/system/role/create",
            headers=auth_headers,
            json=role_data
        )
        
        if create_response.status_code == 200:
            role_id = create_response.json()["data"]["id"]
            
            # 分配菜单 (假设有一些菜单 ID)
            menu_ids = [1, 2, 3]  # 这些菜单 ID 需要实际存在
            
            assign_response = await client.put(
                f"/api/v1/system/role/{role_id}/menus",
                headers=auth_headers,
                json={"menu_ids": menu_ids}
            )
            
            assert assign_response.status_code == 200
            data = assign_response.json()
            assert data["code"] == 200
    
    @pytest.mark.asyncio
    async def test_get_role_menus(self, client: AsyncClient, auth_headers: dict):
        """测试获取角色的菜单列表"""
        # 先创建一个角色
        role_data = TestDataFactory.create_role_data()
        create_response = await client.post(
            "/api/v1/system/role/create",
            headers=auth_headers,
            json=role_data
        )
        
        if create_response.status_code == 200:
            role_id = create_response.json()["data"]["id"]
            
            # 获取角色菜单
            menus_response = await client.get(
                f"/api/v1/system/role/{role_id}/menus",
                headers=auth_headers
            )
            
            assert menus_response.status_code == 200
            data = menus_response.json()
            assert data["code"] == 200
    
    @pytest.mark.asyncio
    async def test_change_role_status(self, client: AsyncClient, auth_headers: dict):
        """测试修改角色状态"""
        # 先创建一个角色
        role_data = TestDataFactory.create_role_data()
        create_response = await client.post(
            "/api/v1/system/role/create",
            headers=auth_headers,
            json=role_data
        )
        
        if create_response.status_code == 200:
            role_id = create_response.json()["data"]["id"]
            
            # 修改状态
            status_response = await client.put(
                f"/api/v1/system/role/{role_id}/status",
                headers=auth_headers,
                json={"status": 0}
            )
            
            assert status_response.status_code == 200
            data = status_response.json()
            assert data["code"] == 200
