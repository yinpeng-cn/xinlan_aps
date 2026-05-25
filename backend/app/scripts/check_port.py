"""检查端口占用并重启后端"""
import os, sys, subprocess, signal, time

os.environ.setdefault("ENVIRONMENT", "dev")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.config.setting import get_settings

def main():
    settings = get_settings()
    port = getattr(settings, "PORT", 8002)
    print(f"目标端口: {port}")
    
    # 检查端口占用
    r = subprocess.run(
        ['powershell', '-NoProfile', '-Command',
         f'netstat -ano | Select-String "LISTENING" | Select-String ":{port}"'],
        capture_output=True, text=True, timeout=15
    )
    if r.stdout.strip():
        print(f"端口 {port} 占用情况:")
        for line in r.stdout.strip().split('\n'):
            line = line.strip()
            if line:
                parts = line.strip().split()
                if len(parts) >= 5:
                    pid = parts[-1]
                    print(f"  PID={pid}: {line}")
    else:
        print(f"端口 {port} 未被占用")

    # 读取.env.dev确认端口
    env_file = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "env", ".env.dev")
    if os.path.exists(env_file):
        with open(env_file) as f:
            for line in f:
                if "PORT" in line and not line.startswith("#"):
                    print(f"  .env.dev: {line.strip()}")

if __name__ == "__main__":
    main()
