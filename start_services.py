"""
启动前后端服务脚本
功能：
1. 检查并初始化甘特图数据
2. 启动后端服务
3. 启动前端服务
"""
import subprocess
import sys
import os
from pathlib import Path


def get_project_root():
    """获取项目根目录"""
    return Path(__file__).parent


def check_and_init_data():
    """检查并初始化数据"""
    print("\n" + "="*60)
    print("步骤 1: 检查并初始化甘特图数据")
    print("="*60 + "\n")
    
    backend_dir = get_project_root() / "backend"
    init_script = backend_dir / "init_gantt_data.py"
    
    if not init_script.exists():
        print(f"❌ 找不到初始化脚本：{init_script}")
        return False
    
    try:
        # 运行初始化脚本（只运行数据检查部分，不运行 API 测试）
        result = subprocess.run(
            [sys.executable, str(init_script)],
            cwd=str(backend_dir),
            capture_output=False,
            encoding='utf-8'
        )
        
        if result.returncode == 0:
            print("\n✅ 数据检查完成\n")
            return True
        else:
            print(f"\n⚠️  数据检查返回码：{result.returncode}\n")
            return True  # 即使失败也继续，因为可能已经有数据了
            
    except Exception as e:
        print(f"❌ 数据检查失败：{e}\n")
        return True  # 即使失败也继续


def start_backend():
    """启动后端服务"""
    print("\n" + "="*60)
    print("步骤 2: 启动后端服务")
    print("="*60 + "\n")
    
    backend_dir = get_project_root() / "backend"
    main_py = backend_dir / "main.py"
    
    if not main_py.exists():
        print(f"❌ 找不到后端主程序：{main_py}")
        return None
    
    print("📍 后端目录:", backend_dir)
    print("🚀 启动命令：python main.py")
    print("\n💡 提示：后端服务将在 http://localhost:8000 启动")
    print("💡 API 文档：http://localhost:8000/docs")
    print("\n按 Ctrl+C 可停止后端服务...\n")
    
    # 在新进程中启动后端
    backend_process = subprocess.Popen(
        [sys.executable, "main.py"],
        cwd=str(backend_dir),
        encoding='utf-8'
    )
    
    return backend_process


def start_frontend():
    """启动前端服务"""
    print("\n" + "="*60)
    print("步骤 3: 启动前端服务")
    print("="*60 + "\n")
    
    frontend_dir = get_project_root() / "frontend"
    package_json = frontend_dir / "package.json"
    
    if not package_json.exists():
        print(f"❌ 找不到前端项目：{frontend_dir}")
        return None
    
    print("📍 前端目录:", frontend_dir)
    print("🚀 启动命令：pnpm dev")
    print("\n💡 提示：前端服务将在 http://localhost:5173 启动")
    print("\n按 Ctrl+C 可停止前端服务...\n")
    
    # 检查是否安装了 pnpm
    try:
        result = subprocess.run(
            ["pnpm", "--version"],
            capture_output=True,
            text=True
        )
        if result.returncode != 0:
            print("⚠️  未检测到 pnpm，请确认已安装:")
            print("   npm install -g pnpm")
            print("\n尝试使用 npm 启动...")
            cmd = ["npm", "run", "dev"]
        else:
            cmd = ["pnpm", "dev"]
    except FileNotFoundError:
        print("⚠️  未找到 pnpm，使用 npm 启动...")
        cmd = ["npm", "run", "dev"]
    
    # 在新进程中启动前端
    frontend_process = subprocess.Popen(
        cmd,
        cwd=str(frontend_dir),
        encoding='utf-8'
    )
    
    return frontend_process


def main():
    """主函数"""
    print("\n" + "="*60)
    print("鑫兰智能辅助排程系统 - 前后端服务启动")
    print("="*60 + "\n")
    
    project_root = get_project_root()
    print(f"📁 项目根目录：{project_root}")
    
    # 步骤 1: 检查并初始化数据
    if not check_and_init_data():
        print("\n⚠️  数据检查失败，但将继续启动服务\n")
    
    # 步骤 2: 启动后端
    backend_process = start_backend()
    if not backend_process:
        print("\n❌ 后端启动失败，退出\n")
        return
    
    # 等待后端启动
    print("\n⏳ 等待后端服务启动 (5 秒)...")
    import time
    time.sleep(5)
    
    # 步骤 3: 启动前端
    frontend_process = start_frontend()
    if not frontend_process:
        print("\n❌ 前端启动失败，退出\n")
        backend_process.terminate()
        return
    
    # 监控进程
    print("\n" + "="*60)
    print("✅ 所有服务已启动")
    print("="*60)
    print("\n📋 服务信息:")
    print("  🔹 后端服务：http://localhost:8000")
    print("  🔹 前端服务：http://localhost:5173")
    print("  🔹 API 文档：http://localhost:8000/docs")
    print("\n💡 按 Ctrl+C 可停止所有服务\n")
    
    try:
        # 等待进程结束
        backend_process.wait()
        frontend_process.wait()
    except KeyboardInterrupt:
        print("\n\n⏹️  正在停止服务...")
        backend_process.terminate()
        frontend_process.terminate()
        print("✅ 所有服务已停止\n")


if __name__ == "__main__":
    main()
