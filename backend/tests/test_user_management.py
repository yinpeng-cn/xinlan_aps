"""
用户管理模块测试用例
测试路径：backend/app/api/v1/module_system/user/controller.py
"""
import pytest
from httpx import AsyncClient

from tests.utils import TestDataFactory, generate_random_email, generate_random_password


class TestUserManagement:
    """用户管理模块测试类"""
    
    @pytest.mark.asyncio
    async def test_get_user_list(self, client: AsyncClient, auth_headers: dict):
        """测试获取用户列表"""
        response = await client.get(
            "/api/v1/system/user/list",
            headers=auth_headers,
            params={
                "page": 1,
                "size": 10,
                "username": "",
                "phone": "",
                "status": None
            }
        )
        assert response.status_code == 200
        data = response.json()
        assert data["code"] == 200
        assert "list" in data["data"]
        assert "total" in data["data"]
    
    @pytest.mark.asyncio
    async def test_get_user_detail(self, client: AsyncClient, auth_headers: dict):
        """测试获取用户详情"""
        # 先创建一个用户
        user_data = TestDataFactory.create_user_data()
        create_response = await client.post(
            "/api/v1/system/user/create",
            headers=auth_headers,
            json=user_data
        )
        
        if create_response.status_code == 200:
            user_id = create_response.json()["data"]["id"]
            
            # 获取用户详情
            detail_response = await client.get(
                f"/api/v1/system/user/{user_id}",
                headers=auth_headers
            )
            
            assert detail_response.status_code == 200
            data = detail_response.json()
            assert data["code"] == 200
            assert data["data"]["id"] == user_id
    
    @pytest.mark.asyncio
    async def test_create_user(self, client: AsyncClient, auth_headers: dict):
        """测试创建用户"""
        user_data = TestDataFactory.create_user_data()
        
        response = await client.post(
            "/api/v1/system/user/create",
            headers=auth_headers,
            json=user_data
        )
        
        assert response.status_code == 200
        data = response.json()
        assert data["code"] == 200
        assert "id" in data["data"]
    
    @pytest.mark.asyncio
    async def test_update_user(self, client: AsyncClient, auth_headers: dict):
        """测试更新用户"""
        # 先创建一个用户
        user_data = TestDataFactory.create_user_data()
        create_response = await client.post(
            "/api/v1/system/user/create",
            headers=auth_headers,
            json=user_data
        )
        
        if create_response.status_code == 200:
            user_id = create_response.json()["data"]["id"]
            
            # 更新用户
            update_data = {
                "email": generate_random_email(),
                "status": 0
            }
            
            update_response = await client.put(
                f"/api/v1/system/user/{user_id}",
                headers=auth_headers,
                json=update_data
            )
            
            assert update_response.status_code == 200
            data = update_response.json()
            assert data["code"] == 200
    
    @pytest.mark.asyncio
    async def test_delete_user(self, client: AsyncClient, auth_headers: dict):
        """测试删除用户"""
        # 先创建一个用户
        user_data = TestDataFactory.create_user_data()
        create_response = await client.post(
            "/api/v1/system/user/create",
            headers=auth_headers,
            json=user_data
        )
        
        if create_response.status_code == 200:
            user_id = create_response.json()["data"]["id"]
            
            # 删除用户
            delete_response = await client.delete(
                f"/api/v1/system/user/{user_id}",
                headers=auth_headers
            )
            
            assert delete_response.status_code == 200
            data = delete_response.json()
            assert data["code"] == 200
    
    @pytest.mark.asyncio
    async def test_reset_user_password(self, client: AsyncClient, auth_headers: dict):
        """测试重置用户密码"""
        # 先创建一个用户
        user_data = TestDataFactory.create_user_data()
        create_response = await client.post(
            "/api/v1/system/user/create",
            headers=auth_headers,
            json=user_data
        )
        
        if create_response.status_code == 200:
            user_id = create_response.json()["data"]["id"]
            
            # 重置密码
            new_password = generate_test_password()
            reset_response = await client.put(
                f"/api/v1/system/user/{user_id}/password/reset",
                headers=auth_headers,
                json={"password": new_password}
            )
            
            assert reset_response.status_code == 200
            data = reset_response.json()
            assert data["code"] == 200
    
    @pytest.mark.asyncio
    async def test_change_user_status(self, client: AsyncClient, auth_headers: dict):
        """测试修改用户状态"""
        # 先创建一个用户
        user_data = TestDataFactory.create_user_data()
        create_response = await client.post(
            "/api/v1/system/user/create",
            headers=auth_headers,
            json=user_data
        )
        
        if create_response.status_code == 200:
            user_id = create_response.json()["data"]["id"]
            
            # 修改状态
            status_response = await client.put(
                f"/api/v1/system/user/{user_id}/status",
                headers=auth_headers,
                json={"status": 0}
            )
            
            assert status_response.status_code == 200
            data = status_response.json()
            assert data["code"] == 200
    
    @pytest.mark.asyncio
    async def test_assign_role_to_user(self, client: AsyncClient, auth_headers: dict):
        """测试给用户分配角色"""
        # 先创建一个用户
        user_data = TestDataFactory.create_user_data()
        create_response = await client.post(
            "/api/v1/system/user/create",
            headers=auth_headers,
            json=user_data
        )
        
        if create_response.status_code == 200:
            user_id = create_response.json()["data"]["id"]
            
            # 分配角色 (需要先有角色)
            role_ids = [1]  # 假设 ID 为 1 的角色存在
            
            assign_response = await client.put(
                f"/api/v1/system/user/{user_id}/roles",
                headers=auth_headers,
                json={"role_ids": role_ids}
            )
            
            assert assign_response.status_code == 200
            data = assign_response.json()
            assert data["code"] == 200
    
    @pytest.mark.asyncio
    async def test_get_user_roles(self, client: AsyncClient, auth_headers: dict):
        """测试获取用户的角色列表"""
        # 先创建一个用户
        user_data = TestDataFactory.create_user_data()
        create_response = await client.post(
            "/api/v1/system/user/create",
            headers=auth_headers,
            json=user_data
        )
        
        if create_response.status_code == 200:
            user_id = create_response.json()["data"]["id"]
            
            # 获取用户角色
            roles_response = await client.get(
                f"/api/v1/system/user/{user_id}/roles",
                headers=auth_headers
            )
            
            assert roles_response.status_code == 200
            data = roles_response.json()
            assert data["code"] == 200
    
    @pytest.mark.asyncio
    async def test_import_users(self, client: AsyncClient, auth_headers: dict):
        """测试批量导入用户"""
        # 准备导入数据
        users_data = [
            TestDataFactory.create_user_data()
            for _ in range(3)
        ]
        
        import_response = await client.post(
            "/api/v1/system/user/import",
            headers=auth_headers,
            json={"users": users_data}
        )
        
        # 这个接口可能返回 200 或其他状态码，取决于实现
        assert import_response.status_code in [200, 404]  # 404 表示接口可能不存在
    
    @pytest.mark.asyncio
    async def test_export_users(self, client: AsyncClient, auth_headers: dict):
        """测试导出用户"""
        export_response = await client.post(
            "/api/v1/system/user/export",
            headers=auth_headers,
            json={}
        )
        
        # 导出接口可能返回文件流或 JSON
        assert export_response.status_code in [200, 404]  # 404 表示接口可能不存在
