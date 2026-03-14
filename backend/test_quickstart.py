"""
快速开始测试脚本

使用方法:
    python test_quickstart.py
    
此脚本用于快速验证测试环境配置是否正确
"""
import asyncio
from httpx import AsyncClient, ASGITransport


async def test_environment():
    """测试环境配置"""
    print("\n" + "="*60)
    print("开始测试环境检查")
    print("="*60 + "\n")
    
    # 动态导入 app
    try:
        from main import create_app
        app = create_app()
    except ImportError as e:
        print(f"❌ 导入应用失败：{e}")
        print("请确保在 backend 目录下运行此脚本")
        return
    except Exception as e:
        print(f"❌ 创建应用失败：{e}")
        return
    
    # 创建测试客户端
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test"
    ) as client:
        
        # 测试 1: 检查应用是否可以访问
        print("✓ 测试 1: 检查应用启动...")
        try:
            response = await client.get("/docs")
            if response.status_code == 200:
                print("  ✅ 应用启动正常，可以访问 API 文档\n")
            else:
                print(f"  ⚠️  API 文档返回状态码：{response.status_code}\n")
        except Exception as e:
            print(f"  ❌ 应用启动失败：{e}\n")
        
        # 测试 2: 测试登录接口
        print("✓ 测试 2: 测试登录接口...")
        try:
            login_data = {"username": "admin", "password": "admin123"}
            response = await client.post(
                "/api/v1/system/auth/login",
                json=login_data
            )
            
            if response.status_code == 200:
                data = response.json()
                if data.get("code") == 200:
                    token = data["data"].get("token", "")
                    print(f"  ✅ 登录成功，获取到 token: {token[:50]}...\n")
                else:
                    print(f"  ⚠️  登录返回错误：{data.get('msg', 'Unknown error')}\n")
            else:
                print(f"  ⚠️  登录接口返回状态码：{response.status_code}\n")
        except Exception as e:
            print(f"  ❌ 登录接口测试失败：{e}\n")
        
        # 测试 3: 测试需要认证的接口
        print("✓ 测试 3: 测试认证接口 (获取用户列表)...")
        try:
            # 先登录获取 token
            login_data = {"username": "admin", "password": "admin123"}
            login_response = await client.post(
                "/api/v1/system/auth/login",
                json=login_data
            )
            
            if login_response.status_code == 200:
                token = login_response.json()["data"]["token"]
                headers = {"Authorization": f"Bearer {token}"}
                
                # 获取用户列表
                user_response = await client.get(
                    "/api/v1/system/user/list",
                    headers=headers,
                    params={"page": 1, "size": 10}
                )
                
                if user_response.status_code == 200:
                    data = user_response.json()
                    if data.get("code") == 200:
                        total = data["data"].get("total", 0)
                        print(f"  ✅ 获取用户列表成功，共有 {total} 个用户\n")
                    else:
                        print(f"  ⚠️  获取用户列表返回错误：{data.get('msg', 'Unknown error')}\n")
                else:
                    print(f"  ⚠️  获取用户列表返回状态码：{user_response.status_code}\n")
            else:
                print("  ⚠️  无法获取 token，跳过此测试\n")
        except Exception as e:
            print(f"  ❌ 认证接口测试失败：{e}\n")
        
        # 测试 4: 测试排程模块接口
        print("✓ 测试 4: 测试排程模块 (获取仪表盘数据)...")
        try:
            login_data = {"username": "admin", "password": "admin123"}
            login_response = await client.post(
                "/api/v1/system/auth/login",
                json=login_data
            )
            
            if login_response.status_code == 200:
                token = login_response.json()["data"]["token"]
                headers = {"Authorization": f"Bearer {token}"}
                
                # 获取仪表盘数据
                dashboard_response = await client.get(
                    "/api/v1/schedule/dashboard/stats",
                    headers=headers
                )
                
                if dashboard_response.status_code == 200:
                    data = dashboard_response.json()
                    if data.get("code") == 200:
                        print(f"  ✅ 获取排程仪表盘数据成功\n")
                    else:
                        print(f"  ⚠️  获取排程仪表盘数据返回错误：{data.get('msg', 'Unknown error')}\n")
                else:
                    print(f"  ⚠️  获取排程仪表盘数据返回状态码：{dashboard_response.status_code}\n")
            else:
                print("  ⚠️  无法获取 token，跳过此测试\n")
        except Exception as e:
            print(f"  ❌ 排程模块测试失败：{e}\n")
    
    print("="*60)
    print("环境检查完成!")
    print("="*60 + "\n")
    
    print("\n下一步:")
    print("1. 如果所有测试通过，可以开始运行完整的测试套件")
    print("2. 运行命令：python run_tests.py -v")
    print("3. 查看测试文档：tests/README.md")
    print("4. 如果有接口测试失败，请检查数据库配置和初始化数据\n")


def main():
    """主函数"""
    print("\n" + "="*60)
    print("鑫兰智能辅助排程系统 - 后端 API 测试环境检查")
    print("="*60 + "\n")
    
    asyncio.run(test_environment())


if __name__ == "__main__":
    main()
