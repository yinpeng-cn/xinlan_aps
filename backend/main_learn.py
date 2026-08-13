import os
from pathlib import Path
from typing import Annotated

import typer
import uvicorn
from alembic import command
from alembic.config import Config
from fastapi import FastAPI

from app.common.enums import EnvironmentEnum
from app.config.path_conf import BASE_DIR

fastapiadmin_cli = typer.Typer()
# 创建一个 Typer 命令行程序，
# 并保存到 fastapiadmin_cli 变量中

# 动态确定 alembic.ini 路径
ALEMBIC_INI_PATH = BASE_DIR / "alembic.ini"
if not ALEMBIC_INI_PATH.exists():
    # 如果打包后找不到，尝试从工作目录找
    ALEMBIC_INI_PATH = Path("alembic.ini")
    # alembic.ini这是一个配置文件 

alembic_cfg = Config(str(ALEMBIC_INI_PATH))
# ALEMBIC_INI_PATH这是配置文件路径，属于Path类型，
# 例如D:\Work\xinlan_schedule\backend\alembic.ini
# str(ALEMBIC_INI_PATH)把Path对象转化为普通字符串，
# 因为Config() 接收字符串路径，它是 Alembic 提供的一个类，用来读取并保存配置
# 把读取后的配置保存到alembic_cfg变量中，方便后续使用

def create_app() -> FastAPI:
# 定义“组装后端系统”的函数
# () 表示不需要传入参数；-> FastAPI表示预计返回一个 FastAPI 对象 
    from app.config.setting import settings
    # 导入当前的系统配置
    # settings 中通常包含：系统名称、接口前缀、服务器地址、服务器端口、开发或生产配置
    from app.plugin.init_app import (
        lifespan,
        # 管理系统的完整生命周期
        register_exceptions,
        # 注册统一异常处理。
        # 例如程序出错时，返回统一格式的错误信息，而不是直接显示内部报错。
        register_files,
        # 注册静态文件路径，让系统能够提供图片、上传文件等内容。
        register_middlewares,
        # 注册中间件。中间件像安检站，
        # 每个请求进入接口前、返回浏览器前都会经过它。
        register_routers,
        # 注册路由，也就是把接口地址接入系统
        # 这是连接具体业务模块最重要的一步。
        reset_api_docs,
        # 设置 FastAPI 自动生成的接口文档
    )
    # 从init_app.py中导入系统组装工具，()表示一次导入多个名字
    # 整体可以理解为先把组装系统需要的零件拿来

    # 创建FastAPI应用
    app = FastAPI(**settings.FASTAPI_CONFIG, lifespan=lifespan)
    # 开始真正“组装后端系统”，创建一个FastAPI应用对象，
    # 传入系统配置和生命周期管理函数
    # ** 会把字典拆成多个参数
    # lifespan=lifespan,告诉 FastAPI：
    # 启动和关闭系统时，执行哪些初始化与清理工作。
    from app.core.logger import setup_logging
    # 导入项目的日志初始化函数。日志就是系统的“运行记录”
    # 例如：服务器是否启动成功、那个接口被访问、程序在哪里出错等等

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
#把组装完成的 FastAPI 应用交给 Uvicorn


# typer.Option是非必填；typer.Argument是必填
@fastapiadmin_cli.command(
# 这段叫“装饰器”，作用是把下面的 run() 函数注册成命令行命令        
    name="run",
    help="启动 FastapiAdmin 服务, 运行 python main.py run --env=dev 不加参数默认 dev 环境",
)
def run(
# 定义了一个名为run的函数，它已经被上一段装饰器注册为命令，
# 所以执行python main.py run时，就会调用这个函数

    env: Annotated[
    # 定义参数env,并且给它添加类型和命令行说明    
        EnvironmentEnum, typer.Option("--env", help="运行环境 (dev, prod)")
        # 规定env的类型EnvironmentEnum，
        # 项目中允许的指主要是dev(开发环境)和prod(生产环境)这
        # 样可以防止输入不支持的环境
        # typer.Option("--env")定义命令行参数名称
        #  help="运行环境 (dev, prod)"告诉使用者这个参数的作用
    ] = EnvironmentEnum.DEV,
    # = EnvironmentEnum.DEV表示设置默认值为开发环境
) -> None:

    """启动FastAPI服务"""

    try:
    # try表示尝试执行下面的代码，如果下面发生错误，
    # 就会跳到except或者finally去处理，避免无人管理    
        os.environ["ENVIRONMENT"] = env.value
         # 设置环境变量，作用是告诉后面的配置代码：当前使用开发环境配置。

        typer.echo(f"项目启动中... 环境: {env.value}")
        # f"...{env.value}"，叫做 f-string，可以把变量值插入文字中。

        from app.config.setting import get_settings, get_settings_no_cache
        # 导入配置函数，其中get_settings用于读取配置，并保存缓存
        # get_settings_no_cache() 用于读取配置，但不保存缓存，确保每次都能重新加载配置

        
        get_settings.cache_clear()
        # 删除 get_settings() 以前保存的配置，确保重新加载配置

        settings = get_settings_no_cache()
        # 不使用缓存，重新创建配置对象

        from app.core.logger import setup_logging
        setup_logging()
        # 导入并执行日志初始化


        from app.utils.banner import worship
        # 显示启动横幅
        worship(env.value)# 
        # 会根据当前环境显示终端启动画面

        # 启动uvicorn服务
        uvicorn.run(
        # 调用 Uvicorn，让服务器开始监听浏览器请求。
        # 程序运行到这里后，终端会一直保持运行。    
            app="main:create_app",
            # 让 Uvicorn 调用main.py里的create_app() 函数，组装 FastAPI 应用

            host=settings.SERVER_HOST,
            # 设置监听地址（读取配置中的服务器地址例如：127.0.0.1）
            port=settings.SERVER_PORT,
            # 设置端口（读取后端端口，例如 8000 或 8001）
            # 假设地址是 127.0.0.1、端口是 8000，
            # 那么浏览器访问地址 http://127.0.0.1:8000

            reload=env.value == EnvironmentEnum.DEV.value,
            # 判断当前环境是不是开发环境
            factory=True,
            # 表示需要调用 create_app() 创建应用
            log_config=None,
            # 告诉Uvicorn不要使用默认日志配置，而是使用我们自己初始化的日志
            # 因为前面已经使用setup_logging()初始化了日志
        )
    except Exception:
        raise
    # 基本等于“不隐藏错误”。
    # 实际上这两行可以省略，错误同样会继续向外抛出；
    # 项目这样写主要是让异常处理结构更明确。
    finally:
        from app.core.logger import cleanup_logging
        # 导入日志清理函数
        cleanup_logging()
        # 执行日志清理，确保日志资源被正确释放


@fastapiadmin_cli.command(
# 使用typer注册一个新的命令行命令，名字叫revision        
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
# __name__是Python内置变量，表示当前模块的名字
# 如果main.py被直接运行，__name__就是"__main__"    
    fastapiadmin_cli()
# 如果main.py被直接运行，就会执行fastapiadmin_cli()，启动命令行程序    
# 这样写的原因：当其它文件导入了main.py时，__name__就不是"__main__"，而是"main"，
# 这样就不会执行fastapiadmin_cli()，避免导入时启动命令行程序