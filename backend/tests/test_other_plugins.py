"""
其他插件模块测试用例集合
包括：应用、监控、数据、推荐、统计、工艺、生成器、示例等模块
"""
import pytest
from httpx import AsyncClient


class TestApplicationModule:
    """应用模块测试类"""
    
    @pytest.mark.asyncio
    async def test_get_ai_apps(self, client: AsyncClient, auth_headers: dict):
        """测试获取 AI 应用列表"""
        response = await client.get(
            "/api/v1/application/ai/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_get_job_list(self, client: AsyncClient, auth_headers: dict):
        """测试获取任务列表"""
        response = await client.get(
            "/api/v1/application/job/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_get_myapp_list(self, client: AsyncClient, auth_headers: dict):
        """测试获取我的应用列表"""
        response = await client.get(
            "/api/v1/application/myapp/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200


class TestMonitorModule:
    """监控模块测试类"""
    
    @pytest.mark.asyncio
    async def test_get_system_monitor(self, client: AsyncClient, auth_headers: dict):
        """测试获取系统监控信息"""
        response = await client.get(
            "/api/v1/monitor/system",
            headers=auth_headers
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_get_server_monitor(self, client: AsyncClient, auth_headers: dict):
        """测试获取服务器监控信息"""
        response = await client.get(
            "/api/v1/monitor/server",
            headers=auth_headers
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_get_database_monitor(self, client: AsyncClient, auth_headers: dict):
        """测试获取数据库监控信息"""
        response = await client.get(
            "/api/v1/monitor/database",
            headers=auth_headers
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_get_cache_monitor(self, client: AsyncClient, auth_headers: dict):
        """测试获取缓存监控信息"""
        response = await client.get(
            "/api/v1/monitor/cache",
            headers=auth_headers
        )
        assert response.status_code == 200


class TestDataModule:
    """数据模块测试类"""
    
    @pytest.mark.asyncio
    async def test_get_data_sources(self, client: AsyncClient, auth_headers: dict):
        """测试获取数据源列表"""
        response = await client.get(
            "/api/v1/data/source/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_create_data_source(self, client: AsyncClient, auth_headers: dict):
        """测试创建数据源"""
        source_data = {
            "name": "test_datasource",
            "type": "mysql",
            "url": "localhost:3306"
        }
        response = await client.post(
            "/api/v1/data/source/create",
            headers=auth_headers,
            json=source_data
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_test_connection(self, client: AsyncClient, auth_headers: dict):
        """测试数据源连接"""
        response = await client.post(
            "/api/v1/data/source/test-connection",
            headers=auth_headers,
            json={"id": 1}
        )
        assert response.status_code == 200


class TestRecommendModule:
    """推荐模块测试类"""
    
    @pytest.mark.asyncio
    async def test_get_recommendations(self, client: AsyncClient, auth_headers: dict):
        """测试获取推荐数据"""
        response = await client.get(
            "/api/v1/recommend/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200


class TestStatisticsModule:
    """统计模块测试类"""
    
    @pytest.mark.asyncio
    async def test_get_production_statistics(self, client: AsyncClient, auth_headers: dict):
        """测试获取生产统计数据"""
        response = await client.get(
            "/api/v1/statistics/production",
            headers=auth_headers,
            params={
                "start_date": "2026-01-01",
                "end_date": "2026-03-14"
            }
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_get_order_statistics(self, client: AsyncClient, auth_headers: dict):
        """测试获取订单统计数据"""
        response = await client.get(
            "/api/v1/statistics/order",
            headers=auth_headers,
            params={
                "start_date": "2026-01-01",
                "end_date": "2026-03-14"
            }
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_get_equipment_statistics(self, client: AsyncClient, auth_headers: dict):
        """测试获取设备统计数据"""
        response = await client.get(
            "/api/v1/statistics/equipment",
            headers=auth_headers,
            params={
                "start_date": "2026-01-01",
                "end_date": "2026-03-14"
            }
        )
        assert response.status_code == 200


class TestProcessModule:
    """工艺模块测试类"""
    
    @pytest.mark.asyncio
    async def test_get_process_routes(self, client: AsyncClient, auth_headers: dict):
        """测试获取工艺路线列表"""
        response = await client.get(
            "/api/v1/process/route/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_create_process_route(self, client: AsyncClient, auth_headers: dict):
        """测试创建工艺路线"""
        route_data = {
            "name": "test_route",
            "steps": ["step1", "step2"]
        }
        response = await client.post(
            "/api/v1/process/route/create",
            headers=auth_headers,
            json=route_data
        )
        assert response.status_code == 200


class TestGeneratorModule:
    """代码生成器模块测试类"""
    
    @pytest.mark.asyncio
    async def test_get_tables(self, client: AsyncClient, auth_headers: dict):
        """测试获取数据库表列表"""
        response = await client.get(
            "/api/v1/generator/table/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_preview_code(self, client: AsyncClient, auth_headers: dict):
        """测试预览生成的代码"""
        response = await client.get(
            "/api/v1/generator/code/preview",
            headers=auth_headers,
            params={"table_name": "test_table"}
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_generate_code(self, client: AsyncClient, auth_headers: dict):
        """测试生成代码"""
        generate_data = {
            "table_name": "test_table",
            "module_name": "test"
        }
        response = await client.post(
            "/api/v1/generator/code/generate",
            headers=auth_headers,
            json=generate_data
        )
        assert response.status_code == 200


class TestExampleModule:
    """示例模块测试类"""
    
    @pytest.mark.asyncio
    async def test_get_demo_list(self, client: AsyncClient, auth_headers: dict):
        """测试获取示例列表"""
        response = await client.get(
            "/api/v1/example/demo/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_create_demo(self, client: AsyncClient, auth_headers: dict):
        """测试创建示例"""
        demo_data = {
            "name": "test_demo",
            "description": "测试示例"
        }
        response = await client.post(
            "/api/v1/example/demo/create",
            headers=auth_headers,
            json=demo_data
        )
        assert response.status_code == 200


class TestDashboardModule:
    """仪表盘模块测试类"""
    
    @pytest.mark.asyncio
    async def test_get_dashboard_data(self, client: AsyncClient, auth_headers: dict):
        """测试获取仪表盘数据"""
        response = await client.get(
            "/api/v1/dashboard/data",
            headers=auth_headers
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_get_dashboard_charts(self, client: AsyncClient, auth_headers: dict):
        """测试获取仪表盘图表数据"""
        response = await client.get(
            "/api/v1/dashboard/charts",
            headers=auth_headers
        )
        assert response.status_code == 200


class TestGPUInference:
    """GPU 推理模块测试类"""
    
    @pytest.mark.asyncio
    async def test_get_inference_tasks(self, client: AsyncClient, auth_headers: dict):
        """测试获取推理任务列表"""
        response = await client.get(
            "/api/v1/gpu-inference/task/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_create_inference_task(self, client: AsyncClient, auth_headers: dict):
        """测试创建推理任务"""
        task_data = {
            "model_name": "resnet50",
            "input_data": "test_input"
        }
        response = await client.post(
            "/api/v1/gpu-inference/task/create",
            headers=auth_headers,
            json=task_data
        )
        assert response.status_code == 200
