import logging
import os
from copy import deepcopy
from pathlib import Path
from typing import Annotated

import typer
import uvicorn
from alembic import command
from alembic.config import Config
from fastapi import FastAPI

# 从根源抑制 watchfiles 热重载检测日志（在 uvicorn import 后立即生效）
from uvicorn.config import LOGGING_CONFIG as _UVICORN_LOG_CONFIG
_UVICORN_LOG_CONFIG["loggers"]["watchfiles"] = {"level": "WARNING", "propagate": True}

from app.common.enums import EnvironmentEnum
from app.config.path_conf import BASE_DIR

fastapiadmin_cli = typer.Typer()

# 动态确定 alembic.ini 路径
ALEMBIC_INI_PATH = BASE_DIR / "alembic.ini"
if not ALEMBIC_INI_PATH.exists():
    # 如果打包后找不到，尝试从工作目录找
    ALEMBIC_INI_PATH = Path("alembic.ini")

alembic_cfg = Config(str(ALEMBIC_INI_PATH))


def create_app() -> FastAPI:
    """创建 FastAPI 应用实例"""
    from app.config.setting import settings
    from app.plugin.init_app import (
        lifespan,
        register_exceptions,
        register_files,
        register_middlewares,
        register_routers,
        reset_api_docs,
    )

    # 创建FastAPI应用
    app = FastAPI(**settings.FASTAPI_CONFIG, lifespan=lifespan)

    from app.core.logger import setup_logging

    # 初始化日志
    setup_logging()
    # 注册各种组件
    register_exceptions(app)
    # 注册中间件
    register_middlewares(app)
    # 注册路由
    register_routers(app)
    # 注册静态文件
    register_files(app)
    # 重设API文档
    reset_api_docs(app)

    return app


# typer.Option是非必填；typer.Argument是必填
@fastapiadmin_cli.command(
    name="run",
    help="启动 FastapiAdmin 服务, 运行 python main.py run --env=dev 不加参数默认 dev 环境",
)
def run(
    env: Annotated[
        EnvironmentEnum, typer.Option("--env", help="运行环境 (dev, prod)")
    ] = EnvironmentEnum.DEV,
) -> None:
    """启动FastAPI服务"""

    try:
        # 设置环境变量
        os.environ["ENVIRONMENT"] = env.value
        typer.echo(f"项目启动中... 环境: {env.value}")

        # 清除配置缓存，确保重新加载配置
        from app.config.setting import get_settings, get_settings_no_cache

        get_settings.cache_clear()
        # 使用无缓存版本确保重新加载
        settings = get_settings_no_cache()

        from app.core.logger import setup_logging

        setup_logging()

        # 显示启动横幅
        from app.utils.banner import worship

        worship(env.value)

        # 启动uvicorn服务
        uvicorn.run(
            app="main:create_app",
            host=settings.SERVER_HOST,
            port=settings.SERVER_PORT,
            reload=env.value == EnvironmentEnum.DEV.value,
            factory=True,
            log_config=None,
            reload_excludes=["logs/*", "__pycache__/*", ".pytest_cache/*", "*.log", "*.log.gz"],
        )
    except Exception:
        raise
    finally:
        from app.core.logger import cleanup_logging

        cleanup_logging()


@fastapiadmin_cli.command(
    name="revision",
    help="生成新的 Alembic 迁移脚本, 运行 python main.py revision --env=dev",
)
def revision(
    env: Annotated[
        EnvironmentEnum, typer.Option("--env", help="运行环境 (dev, prod)")
    ] = EnvironmentEnum.DEV,
) -> None:
    """生成新的 Alembic 迁移脚本"""
    os.environ["ENVIRONMENT"] = env.value
    command.revision(alembic_cfg, autogenerate=True, message="迁移脚本")
    typer.echo("迁移脚本已生成")


@fastapiadmin_cli.command(
    name="upgrade",
    help="应用最新的 Alembic 迁移, 运行 python main.py upgrade --env=dev",
)
def upgrade(
    env: Annotated[
        EnvironmentEnum, typer.Option("--env", help="运行环境 (dev, prod)")
    ] = EnvironmentEnum.DEV,
) -> None:
    """应用最新的 Alembic 迁移"""
    os.environ["ENVIRONMENT"] = env.value
    command.upgrade(alembic_cfg, "head")
    typer.echo("所有迁移已应用。")


if __name__ == "__main__":
    fastapiadmin_cli()
