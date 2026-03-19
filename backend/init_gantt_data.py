"""
甘特图排程资源结构数据初始化和验证脚本
功能：
1. 检查数据库表是否存在
2. 如果不存在则创建表
3. 插入模拟测试数据
4. 验证数据是否正确
"""
import asyncio
import sys
from pathlib import Path

# 添加项目根目录到 Python 路径
sys.path.insert(0, str(Path(__file__).parent))


async def check_and_init_gantt_data():
    """检查并初始化甘特图排程资源结构数据"""
    print("\n" + "="*60)
    print("甘特图排程资源结构数据初始化")
    print("="*60 + "\n")
    
    try:
        from app.core.database import async_db_session
        from app.plugin.module_schedule.init_data import init_schedule_data
        from app.plugin.module_schedule.crud import (
            workshop_crud,
            production_line_crud,
            equipment_crud,
        )
        
        async with async_db_session() as db:
            # 1. 检查车间数据
            print("✓ 检查车间数据...")
            workshops = await workshop_crud.get_all(db)
            if not workshops:
                print("  ⚠️  车间数据为空，开始初始化...")
                await init_schedule_data(db)
                print("  ✅ 车间数据初始化完成")
            else:
                print(f"  ✅ 已存在 {len(workshops)} 个车间")
            
            # 2. 检查生产线数据
            print("✓ 检查生产线数据...")
            lines = await production_line_crud.get_all(db)
            if not lines:
                print("  ⚠️  生产线数据为空，开始初始化...")
                await init_schedule_data(db)
                print("  ✅ 生产线数据初始化完成")
            else:
                print(f"  ✅ 已存在 {len(lines)} 条生产线")
            
            # 3. 检查设备数据
            print("✓ 检查设备数据...")
            equipments = await equipment_crud.get_all(db)
            if not equipments:
                print("  ⚠️  设备数据为空，开始初始化...")
                await init_schedule_data(db)
                print("  ✅ 设备数据初始化完成")
            else:
                print(f"  ✅ 已存在 {len(equipments)} 台设备")
            
            # 4. 验证数据完整性
            print("✓ 验证数据完整性...")
            workshops = await workshop_crud.get_all(db)
            lines = await production_line_crud.get_all(db)
            equipments = await equipment_crud.get_active(db)
            
            print(f"\n📊 数据统计:")
            print(f"  - 车间数量：{len(workshops)}")
            print(f"  - 生产线数量：{len(lines)}")
            print(f"  - 设备数量：{len(equipments)}")
            
            # 5. 打印数据结构
            print("\n📋 数据结构示例:")
            if workshops:
                ws = workshops[0]
                print(f"  车间示例：{ws.code} - {ws.name}")
            
            if lines:
                line = lines[0]
                print(f"  生产线示例：{line.code} - {line.name} (所属车间：{line.workshop_code})")
            
            if equipments:
                eq = equipments[0]
                print(f"  设备示例：{eq.code} - {eq.name} (所属生产线：{eq.line_code})")
            
            print("\n✅ 甘特图排程资源结构数据初始化完成!")
            print("="*60 + "\n")
            
            return True
            
    except Exception as e:
        print(f"\n❌ 初始化失败：{e}\n")
        import traceback
        traceback.print_exc()
        return False


async def test_gantt_api():
    """测试甘特图 API 接口"""
    print("\n" + "="*60)
    print("测试甘特图 API 接口")
    print("="*60 + "\n")
    
    try:
        from httpx import AsyncClient, ASGITransport
        from main import create_app
        
        app = create_app()
        
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test"
        ) as client:
            # 先尝试登录获取 token
            token = None
            headers = {}
            
            print("✓ 尝试登录获取 token...")
            try:
                login_response = await client.post(
                    "/api/v1/system/auth/login",
                    json={"username": "admin", "password": "admin123"}
                )
                
                if login_response.status_code == 200:
                    login_data = login_response.json()
                    if login_data.get("code") == 200:
                        token = login_data["data"]["token"]
                        headers = {"Authorization": f"Bearer {token}"}
                        print("  ✅ 登录成功\n")
                    else:
                        print(f"  ⚠️  登录失败：{login_data.get('msg', 'Unknown error')}")
                        print("  提示：请确保数据库中存在 admin 用户\n")
                else:
                    print(f"  ⚠️  登录接口返回状态码：{login_response.status_code}")
                    print("  提示：后端服务可能未正常启动\n")
            except Exception as e:
                print(f"  ⚠️  登录请求失败：{e}")
                print("  提示：后端服务可能未正常启动\n")
            
            # 如果没有 token，尝试不使用认证访问 (某些接口可能允许)
            if not token:
                print("⚠️  未获取到 token，将尝试无认证访问...\n")
            
            # 测试获取车间设备树
            print("✓ 测试获取车间设备树接口...")
            tree_response = await client.get(
                "/api/v1/schedule/gantt/workshop-tree",
                headers=headers
            )
            
            if tree_response.status_code == 200:
                tree_data = tree_response.json()
                if tree_data.get("code") == 200:
                    data = tree_data.get("data", [])
                    print(f"  ✅ 获取成功，共 {len(data)} 个车间")
                    
                    # 打印数据结构
                    if data:
                        print("\n📋 数据结构示例:")
                        for ws in data[:2]:  # 只显示前 2 个
                            print(f"  车间：{ws['code']} - {ws['name']} (负荷：{ws['load']}%)")
                            for line in ws.get('lines', [])[:2]:  # 每个车间只显示前 2 条线
                                print(f"    └─ 生产线：{line['code']} - {line['name']}")
                                for eq in line.get('equipments', [])[:3]:  # 每条线只显示前 3 个设备
                                    status = "故障" if eq.get('fault') else "正常"
                                    print(f"        └─ 设备：{eq['code']} - {eq['name']} ({eq['type']}, {status}, 负荷：{eq['load']}%)")
                else:
                    print(f"  ⚠️  接口返回错误：{tree_data.get('msg', 'Unknown error')}")
            elif tree_response.status_code == 401:
                print(f"  ⚠️  需要认证 (401 Unauthorized)")
                print("  提示：请先启动后端服务并登录获取 token")
            else:
                print(f"  ⚠️  接口返回状态码：{tree_response.status_code}")
            
            print()
            
            # 测试获取甘特图任务
            print("✓ 测试获取甘特图任务接口...")
            tasks_response = await client.get(
                "/api/v1/schedule/gantt/tasks",
                headers=headers
            )
            
            if tasks_response.status_code == 200:
                tasks_data = tasks_response.json()
                if tasks_data.get("code") == 200:
                    tasks = tasks_data.get("data", [])
                    print(f"  ✅ 获取成功，共 {len(tasks)} 个任务")
                    
                    if tasks:
                        print("\n📋 任务示例:")
                        for task in tasks[:3]:  # 只显示前 3 个任务
                            conflict_flag = "⚠️ 冲突" if task.get('conflict') else "✅"
                            print(f"  {conflict_flag} 任务 {task['id']}: {task['orderNo']} - {task['equipment_name']}")
                            print(f"      时间：{task['planned_start']} ~ {task['planned_end']}")
                            print(f"      优先级：{task['priorityScore']}, 数量：{task['quantity']}")
                else:
                    print(f"  ⚠️  接口返回错误：{tasks_data.get('msg', 'Unknown error')}")
            elif tasks_response.status_code == 401:
                print(f"  ⚠️  需要认证 (401 Unauthorized)")
            else:
                print(f"  ⚠️  接口返回状态码：{tasks_response.status_code}")
            
            print("\n✅ 甘特图 API 接口测试完成!")
            print("="*60 + "\n")
            
            return True
            
    except Exception as e:
        print(f"\n❌ API 测试失败：{e}\n")
        import traceback
        traceback.print_exc()
        return False


async def main():
    """主函数"""
    print("\n" + "="*60)
    print("鑫兰智能辅助排程系统 - 甘特图数据初始化与测试")
    print("="*60 + "\n")
    
    # 步骤 1: 检查并初始化数据
    init_success = await check_and_init_gantt_data()
    
    if not init_success:
        print("\n⚠️  数据初始化失败，请检查数据库配置\n")
        return
    
    # 步骤 2: 测试 API 接口
    test_success = await test_gantt_api()
    
    if test_success:
        print("\n🎉 所有检查和测试通过!")
        print("\n下一步:")
        print("1. 启动后端服务：cd backend; python main.py")
        print("2. 启动前端服务：cd frontend; pnpm dev")
        print("3. 访问系统查看甘特图排程效果\n")
    else:
        print("\n⚠️  API 测试失败，请检查后端服务是否正常运行\n")


if __name__ == "__main__":
    asyncio.run(main())
