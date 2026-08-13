"""
测试配置模块
"""
import os
from pathlib import Path

os.environ.setdefault("CAPTCHA_ENABLE", "false")
os.environ.setdefault("OPERATION_LOG_RECORD", "false")

from tests import (
    auth_headers,
    auth_token,
    authenticated_client,
    client,
    db_session,
    event_loop,
    sync_client,
)

# 项目根目录
BASE_DIR = Path(__file__).resolve().parent.parent.parent

# 测试数据库配置
TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"

# 测试配置
class TestSettings:
    """测试设置"""
    # 使用测试数据库
    DATABASE_URL = TEST_DATABASE_URL
    
    # 关闭操作日志记录以加速测试
    OPERATION_LOG_RECORD = False
    
    # JWT 密钥
    JWT_SECRET_KEY = "test-secret-key-for-testing"
    
    # Token 过期时间 (秒)
    ACCESS_TOKEN_EXPIRE_MINUTES = 60
    
    # 默认管理员密码
    DEFAULT_ADMIN_PASSWORD = "admin123"
    
    # Redis 配置 (如果需要)
    REDIS_HOST = "localhost"
    REDIS_PORT = 6379

# 测试数据目录
TEST_DATA_DIR = BASE_DIR / "backend" / "tests" / "data"
