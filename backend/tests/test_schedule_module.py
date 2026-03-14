"""
辅助排程模块测试用例
测试路径：backend/app/plugin/module_schedule/controller.py

这是核心业务模块，包含多个子功能：
- 仪表盘 (Dashboard)
- 方案管理 (Scenario)
- 订单管理 (Order)
- 物料管理 (Material)
- 设备管理 (Master Data)
- 排程执行 (Schedule Execute)
- 甘特图 (Gantt)
- 历史记录 (History)
- 任务管理 (Task)
- 急单管理 (Rush Order)
- 故障管理 (Fault)
- 审核管理 (Audit)
- 配置管理 (Config)
"""
import pytest
from httpx import AsyncClient


class TestScheduleDashboard:
    """排程仪表盘测试类"""
    
    @pytest.mark.asyncio
    async def test_get_dashboard_stats(self, client: AsyncClient, auth_headers: dict):
        """测试获取仪表盘统计数据"""
        response = await client.get(
            "/api/v1/schedule/dashboard/stats",
            headers=auth_headers
        )
        assert response.status_code == 200
        data = response.json()
        assert data["code"] == 200
        # 应该包含待排订单数、设备利用率等统计信息
        assert "data" in data
    
    @pytest.mark.asyncio
    async def test_get_dashboard_alerts(self, client: AsyncClient, auth_headers: dict):
        """测试获取实时预警"""
        response = await client.get(
            "/api/v1/schedule/dashboard/alerts",
            headers=auth_headers
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_get_equipment_load(self, client: AsyncClient, auth_headers: dict):
        """测试获取设备负荷分布"""
        response = await client.get(
            "/api/v1/schedule/dashboard/equipment-load",
            headers=auth_headers
        )
        assert response.status_code == 200


class TestScheduleScenario:
    """排程方案管理测试类"""
    
    @pytest.mark.asyncio
    async def test_get_scenario_list(self, client: AsyncClient, auth_headers: dict):
        """测试获取方案列表"""
        response = await client.get(
            "/api/v1/schedule/scenario/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_create_scenario(self, client: AsyncClient, auth_headers: dict):
        """测试创建排程方案"""
        scenario_data = {
            "name": f"scenario_test_001",
            "description": "测试方案",
            "params": {
                "schedule_days": 60,
                "date_weight": 30,
                "customer_weight": 25,
                "amount_weight": 20,
                "material_weight": 10
            }
        }
        response = await client.post(
            "/api/v1/schedule/scenario/create",
            headers=auth_headers,
            json=scenario_data
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_update_scenario(self, client: AsyncClient, auth_headers: dict):
        """测试更新方案"""
        # 假设已有一个方案 ID 为 1
        update_data = {
            "name": "updated_scenario",
            "description": "更新后的描述"
        }
        response = await client.put(
            "/api/v1/schedule/scenario/1",
            headers=auth_headers,
            json=update_data
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_delete_scenario(self, client: AsyncClient, auth_headers: dict):
        """测试删除方案"""
        response = await client.delete(
            "/api/v1/schedule/scenario/1",
            headers=auth_headers
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_set_current_scenario(self, client: AsyncClient, auth_headers: dict):
        """测试设置当前方案"""
        response = await client.put(
            "/api/v1/schedule/scenario/1/set-current",
            headers=auth_headers
        )
        assert response.status_code == 200


class TestScheduleOrder:
    """订单管理测试类"""
    
    @pytest.mark.asyncio
    async def test_get_order_list(self, client: AsyncClient, auth_headers: dict):
        """测试获取订单列表"""
        response = await client.get(
            "/api/v1/schedule/order/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_get_order_detail(self, client: AsyncClient, auth_headers: dict):
        """测试获取订单详情"""
        response = await client.get(
            "/api/v1/schedule/order/1",
            headers=auth_headers
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_import_orders(self, client: AsyncClient, auth_headers: dict):
        """测试导入订单"""
        import_data = {
            "orders": [
                {
                    "order_code": "ORD_TEST_001",
                    "customer_name": "测试客户",
                    "quantity": 100,
                    "delivery_date": "2026-04-01"
                }
            ]
        }
        response = await client.post(
            "/api/v1/schedule/order/import",
            headers=auth_headers,
            json=import_data
        )
        assert response.status_code == 200


class TestScheduleMaterial:
    """物料管理测试类"""
    
    @pytest.mark.asyncio
    async def test_get_material_list(self, client: AsyncClient, auth_headers: dict):
        """测试获取物料列表"""
        response = await client.get(
            "/api/v1/schedule/material/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_create_material(self, client: AsyncClient, auth_headers: dict):
        """测试创建物料"""
        material_data = {
            "material_code": "MAT_TEST_001",
            "material_name": "测试物料",
            "specification": "规格 A",
            "unit": "个"
        }
        response = await client.post(
            "/api/v1/schedule/material/create",
            headers=auth_headers,
            json=material_data
        )
        assert response.status_code == 200


class TestScheduleMasterData:
    """主数据管理测试类"""
    
    @pytest.mark.asyncio
    async def test_get_equipment_list(self, client: AsyncClient, auth_headers: dict):
        """测试获取设备列表"""
        response = await client.get(
            "/api/v1/schedule/master-data/equipment/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_get_process_list(self, client: AsyncClient, auth_headers: dict):
        """测试获取工序列表"""
        response = await client.get(
            "/api/v1/schedule/master-data/process/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_get_customer_list(self, client: AsyncClient, auth_headers: dict):
        """测试获取客户列表"""
        response = await client.get(
            "/api/v1/schedule/master-data/customer/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200


class TestScheduleExecute:
    """排程执行测试类"""
    
    @pytest.mark.asyncio
    async def test_start_scheduling(self, client: AsyncClient, auth_headers: dict):
        """测试开始排程"""
        schedule_params = {
            "scenario_id": 1,
            "start_date": "2026-03-14",
            "end_date": "2026-05-13"
        }
        response = await client.post(
            "/api/v1/schedule/execute/start",
            headers=auth_headers,
            json=schedule_params
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_stop_scheduling(self, client: AsyncClient, auth_headers: dict):
        """测试停止排程"""
        response = await client.post(
            "/api/v1/schedule/execute/stop",
            headers=auth_headers
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_get_scheduling_status(self, client: AsyncClient, auth_headers: dict):
        """测试获取排程状态"""
        response = await client.get(
            "/api/v1/schedule/execute/status",
            headers=auth_headers
        )
        assert response.status_code == 200


class TestScheduleGantt:
    """甘特图测试类"""
    
    @pytest.mark.asyncio
    async def test_get_gantt_data(self, client: AsyncClient, auth_headers: dict):
        """测试获取甘特图数据"""
        response = await client.get(
            "/api/v1/schedule/gantt/data",
            headers=auth_headers,
            params={
                "start_date": "2026-03-14",
                "end_date": "2026-05-13"
            }
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_get_gantt_orders(self, client: AsyncClient, auth_headers: dict):
        """测试获取甘特图订单数据"""
        response = await client.get(
            "/api/v1/schedule/gantt/orders",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200


class TestScheduleHistory:
    """历史记录测试类"""
    
    @pytest.mark.asyncio
    async def test_get_history_list(self, client: AsyncClient, auth_headers: dict):
        """测试获取排程历史列表"""
        response = await client.get(
            "/api/v1/schedule/history/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_restore_history(self, client: AsyncClient, auth_headers: dict):
        """测试恢复历史记录"""
        response = await client.post(
            "/api/v1/schedule/history/1/restore",
            headers=auth_headers
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_delete_history(self, client: AsyncClient, auth_headers: dict):
        """测试删除历史记录"""
        response = await client.delete(
            "/api/v1/schedule/history/1",
            headers=auth_headers
        )
        assert response.status_code == 200


class TestScheduleTask:
    """任务管理测试类"""
    
    @pytest.mark.asyncio
    async def test_get_task_list(self, client: AsyncClient, auth_headers: dict):
        """测试获取任务列表"""
        response = await client.get(
            "/api/v1/schedule/task/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_get_task_detail(self, client: AsyncClient, auth_headers: dict):
        """测试获取任务详情"""
        response = await client.get(
            "/api/v1/schedule/task/1",
            headers=auth_headers
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_cancel_task(self, client: AsyncClient, auth_headers: dict):
        """测试取消任务"""
        response = await client.post(
            "/api/v1/schedule/task/1/cancel",
            headers=auth_headers
        )
        assert response.status_code == 200


class TestScheduleRushOrder:
    """急单管理测试类"""
    
    @pytest.mark.asyncio
    async def test_get_rush_order_list(self, client: AsyncClient, auth_headers: dict):
        """测试获取急单列表"""
        response = await client.get(
            "/api/v1/schedule/rush-order/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_add_rush_order(self, client: AsyncClient, auth_headers: dict):
        """测试添加急单"""
        rush_order_data = {
            "order_code": "RUSH_ORD_001",
            "priority": "high",
            "reason": "紧急插单"
        }
        response = await client.post(
            "/api/v1/schedule/rush-order/add",
            headers=auth_headers,
            json=rush_order_data
        )
        assert response.status_code == 200


class TestScheduleFault:
    """故障管理测试类"""
    
    @pytest.mark.asyncio
    async def test_get_fault_list(self, client: AsyncClient, auth_headers: dict):
        """测试获取故障列表"""
        response = await client.get(
            "/api/v1/schedule/fault/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_report_fault(self, client: AsyncClient, auth_headers: dict):
        """测试上报故障"""
        fault_data = {
            "equipment_code": "EQ001",
            "fault_type": "机械故障",
            "description": "设备异常"
        }
        response = await client.post(
            "/api/v1/schedule/fault/report",
            headers=auth_headers,
            json=fault_data
        )
        assert response.status_code == 200


class TestScheduleAudit:
    """审核管理测试类"""
    
    @pytest.mark.asyncio
    async def test_get_audit_list(self, client: AsyncClient, auth_headers: dict):
        """测试获取审核列表"""
        response = await client.get(
            "/api/v1/schedule/audit/list",
            headers=auth_headers,
            params={"page": 1, "size": 10}
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_approve_schedule(self, client: AsyncClient, auth_headers: dict):
        """测试审核通过排程"""
        response = await client.post(
            "/api/v1/schedule/audit/1/approve",
            headers=auth_headers
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_reject_schedule(self, client: AsyncClient, auth_headers: dict):
        """测试审核拒绝排程"""
        response = await client.post(
            "/api/v1/schedule/audit/1/reject",
            headers=auth_headers,
            json={"reason": "不符合生产计划"}
        )
        assert response.status_code == 200


class TestScheduleConfig:
    """配置管理测试类"""
    
    @pytest.mark.asyncio
    async def test_get_config(self, client: AsyncClient, auth_headers: dict):
        """测试获取配置"""
        response = await client.get(
            "/api/v1/schedule/config",
            headers=auth_headers
        )
        assert response.status_code == 200
    
    @pytest.mark.asyncio
    async def test_update_config(self, client: AsyncClient, auth_headers: dict):
        """测试更新配置"""
        config_data = {
            "auto_schedule": True,
            "schedule_time": "02:00"
        }
        response = await client.put(
            "/api/v1/schedule/config",
            headers=auth_headers,
            json=config_data
        )
        assert response.status_code == 200
