import sys
from pathlib import Path

def get_base_dir() -> Path:
    """
    获取项目根目录。
    支持 Nuitka 打包后的环境（单文件或文件夹模式）。
    """
    # 检查是否在 Nuitka 打包环境中运行
    if getattr(sys, "__compiled__", None) is not None:
        # Nuitka 单文件模式：sys.executable 指向临时解压目录中的可执行文件
        # 但配置文件应该在原始可执行文件所在目录
        # 通过 sys.argv[0] 可以获取原始可执行文件路径
        original_executable = Path(sys.argv[0]).resolve()
        if original_executable.is_file():
            return original_executable.parent
        # 如果 sys.argv[0] 不可用，尝试使用 sys.executable 的父目录
        return Path(sys.executable).parent
    
    # 源码模式：使用当前文件路径计算
    return Path(__file__).parent.parent.parent


# 项目根目录
BASE_DIR = get_base_dir()

# alembic 迁移文件存放路径
ALEMBIC_VERSION_DIR = BASE_DIR / "app" / "alembic" / "versions"

# 日志文件路径
LOG_DIR = BASE_DIR / "logs"

# 静态资源目录
STATIC_DIR = BASE_DIR / "static"

# 上传文件目录
UPLOAD_DIR = STATIC_DIR / "upload"

# 下载文件目录
DOWNLOAD_DIR = STATIC_DIR / "download"

# 环境配置目录
ENV_DIR = BASE_DIR / "env"

# 初始化脚本
SCRIPT_DIR: Path = BASE_DIR / "app" / "scripts" / "data"

# SQL 初始化脚本目录（按数据库类型分子目录）
SQL_DIR: Path = BASE_DIR / "sql"

# 模版文件配置
TEMPLATE_DIR: Path = BASE_DIR / "templates"

# banner.txt 文件路径
BANNER_FILE = BASE_DIR / "banner.txt"

