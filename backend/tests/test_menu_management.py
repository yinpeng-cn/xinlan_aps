"""
菜单管理模块测试用例
测试路径：backend/app/api/v1/module_system/menu/controller.py
"""
import pytest
from httpx import AsyncClient

from tests.utils import TestDataFactory


class TestMenuManagement:
    """菜单管理模块测试类"""
    
    @pytest.mark.asyncio
    async def test_get_menu_tree(self, client: AsyncClient, auth_headers: dict):
        """测试获取菜单树"""
        response = await client.get(
            "/api/v1/system/menu/tree",
            headers=auth_headers
        )
        assert response.status_code == 200
        data = response.json()
        assert data["code"] == 200
        assert isinstance(data["data"], list)
    
    @pytest.mark.asyncio
    async def test_get_menu_list(self, client: AsyncClient, auth_headers: dict):
        """测试获取菜单列表"""
        response = await client.get(
            "/api/v1/system/menu/list",
            headers=auth_headers,
            params={
                "title": "",
                "status": None
            }
        )
        assert response.status_code == 200
        data = response.json()
        assert data["code"] == 200
        assert "list" in data["data"]
    
    @pytest.mark.asyncio
    async def test_get_menu_detail(self, client: AsyncClient, auth_headers: dict):
        """测试获取菜单详情"""
        # 先创建一个菜单
        menu_data = TestDataFactory.create_menu_data()
        create_response = await client.post(
            "/api/v1/system/menu/create",
            headers=auth_headers,
            json=menu_data
        )
        
        if create_response.status_code == 200:
            menu_id = create_response.json()["data"]["id"]
            
            # 获取菜单详情
            detail_response = await client.get(
                f"/api/v1/system/menu/{menu_id}",
                headers=auth_headers
            )
            
            assert detail_response.status_code == 200
            data = detail_response.json()
            assert data["code"] == 200
            assert data["data"]["id"] == menu_id
    
    @pytest.mark.asyncio
    async def test_create_menu(self, client: AsyncClient, auth_headers: dict):
        """测试创建菜单"""
        menu_data = TestDataFactory.create_menu_data()
        
        response = await client.post(
            "/api/v1/system/menu/create",
            headers=auth_headers,
            json=menu_data
        )
        
        assert response.status_code == 200
        data = response.json()
        assert data["code"] == 200
        assert "id" in data["data"]
    
    @pytest.mark.asyncio
    async def test_update_menu(self, client: AsyncClient, auth_headers: dict):
        """测试更新菜单"""
        # 先创建一个菜单
        menu_data = TestDataFactory.create_menu_data()
        create_response = await client.post(
            "/api/v1/system/menu/create",
            headers=auth_headers,
            json=menu_data
        )
        
        if create_response.status_code == 200:
            menu_id = create_response.json()["data"]["id"]
            
            # 更新菜单
            update_data = {
                "title": f"updated_menu_{menu_id}",
                "path": f"/updated/{menu_id}",
                "status": 0
            }
            
            update_response = await client.put(
                f"/api/v1/system/menu/{menu_id}",
                headers=auth_headers,
                json=update_data
            )
            
            assert update_response.status_code == 200
            data = update_response.json()
            assert data["code"] == 200
    
    @pytest.mark.asyncio
    async def test_delete_menu(self, client: AsyncClient, auth_headers: dict):
        """测试删除菜单"""
        # 先创建一个菜单
        menu_data = TestDataFactory.create_menu_data()
        create_response = await client.post(
            "/api/v1/system/menu/create",
            headers=auth_headers,
            json=menu_data
        )
        
        if create_response.status_code == 200:
            menu_id = create_response.json()["data"]["id"]
            
            # 删除菜单
            delete_response = await client.delete(
                f"/api/v1/system/menu/{menu_id}",
                headers=auth_headers
            )
            
            assert delete_response.status_code == 200
            data = delete_response.json()
            assert data["code"] == 200
    
    @pytest.mark.asyncio
    async def test_change_menu_status(self, client: AsyncClient, auth_headers: dict):
        """测试修改菜单状态"""
        # 先创建一个菜单
        menu_data = TestDataFactory.create_menu_data()
        create_response = await client.post(
            "/api/v1/system/menu/create",
            headers=auth_headers,
            json=menu_data
        )
        
        if create_response.status_code == 200:
            menu_id = create_response.json()["data"]["id"]
            
            # 修改状态
            status_response = await client.put(
                f"/api/v1/system/menu/{menu_id}/status",
                headers=auth_headers,
                json={"status": 0}
            )
            
            assert status_response.status_code == 200
            data = status_response.json()
            assert data["code"] == 200
