import re
from collections.abc import AsyncGenerator
from typing import Any

from fastapi import Depends, FastAPI
from fastapi.concurrency import asynccontextmanager
from fastapi.openapi.docs import (
    get_redoc_html,
    get_swagger_ui_html,
    get_swagger_ui_oauth2_redirect_html,
)
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi_limiter import FastAPILimiter
from fastapi_limiter.depends import RateLimiter

from app.config.setting import settings
from app.core.exceptions import handle_exception
from app.core.http_limit import http_limit_callback, ws_limit_callback
from app.core.logger import log
from app.scripts.initialize import InitializeData
from app.utils.common_util import import_module, import_modules_async
from app.utils.console import console_close, console_run


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[Any, Any]:
    """
    自定义 FastAPI 应用生命周期。

    参数:
    - app (FastAPI): FastAPI 应用实例。

    返回:
    - AsyncGenerator[Any, Any]: 生命周期上下文生成器。
    """
    from app.api.v1.module_system.dict.service import DictDataService
    from app.api.v1.module_system.params.service import ParamsService

    try:
        await InitializeData().init_db()
        log.info(f"✅ {settings.DATABASE_TYPE}数据库初始化完成")

        await import_modules_async(
            modules=settings.EVENT_LIST, desc="全局事件", app=app, status=True
        )
        log.info("✅ 全局事件模块加载完成")

        # 获取 redis 连接（如果 REDIS_ENABLE=False，则为 None）
        redis = getattr(app.state, "redis", None)

        await ParamsService().init_config_service(redis=redis)
        log.info("✅ 系统配置初始化完成")
        await DictDataService().init_dict_service(redis=redis)
        log.info("✅ 数据字典初始化完成")

        # 只有在启用 Redis 时才初始化限流器
        if settings.REDIS_ENABLE:
            await FastAPILimiter.init(
                redis=redis,
                prefix=settings.REQUEST_LIMITER_REDIS_PREFIX,
                http_callback=http_limit_callback,
                ws_callback=ws_limit_callback,
            )
            log.info("✅ 请求限流器初始化完成")
        else:
            log.info("⚠️ Redis 未启用，请求限流器跳过初始化")

        # 初始化定时任务调度器
        from app.utils.scheduler_util import SchedulerUtil

        # 持久化任务可能已经到期，等执行器和内置任务登记完成后再开始调度。
        scheduler = await SchedulerUtil.init_system_scheduler(paused=True)

        # 注册 OAuth 到期检查定时任务（每5分钟执行一次）
        from app.utils.oauth_expire_check import check_expired_oauth_clients
        await _init_oauth_expire_notice_template(app)
        SchedulerUtil.add_interval_job(
            func=check_expired_oauth_clients,
            job_id="oauth_expire_check",
            minutes=5,
            name="OAuth客户端到期检查",
            replace_existing=True,
        )

        # 启动后立即执行一次到期检查，避免等待 5 分钟触发
        await check_expired_oauth_clients()
        log.info("🔍 已触发 OAuth 到期启动检查")

        # 操作日志保留期清理：每天 04:10（错开 03:30 的 ERP 全量迁移）。
        # 该任务会物理删除 sys_log 过期行，故不在启动时立即执行。
        from app.utils.log_retention_check import cleanup_expired_operation_logs

        SchedulerUtil.add_cron_job(
            func=cleanup_expired_operation_logs,
            job_id="log_retention_cleanup",
            cron_expression="0 10 4 * * *",
            name="操作日志保留期清理",
            replace_existing=True,
        )

        # 整库自动备份：启动时登记；页面保存策略后在事务提交时重新登记。
        from app.plugin.module_xinlan.integration.backup import BackupService

        # 恢复演练收尾要额外连维护库（postgres），数据库连接打满时会被拒。
        # 它只清理上次中断的演练记录，不该因为连不上库就让整个后端起不来。
        try:
            await BackupService.recover_drills()
        except Exception as error:
            log.error(f"⚠️ 恢复演练收尾跳过（{type(error).__name__}）：{error!s}")
        backup_policy = await BackupService.policy(None)
        BackupService.register_schedule(backup_policy)
        log.info(
            f"🗄️ 整库自动备份已登记：{backup_policy['frequency_text']} {backup_policy['time']}"
            f"（下次 {backup_policy['next_run']:%Y-%m-%d %H:%M}，保留 {backup_policy['keep_count']} 个版本）"
        )

        # 织轴生命周期事件驱动（协议 §10.2/§10.5）：Oracle 出入库/上机/了机实际凭据 + APS 时间轴中间态。
        # 入库后须等周转缓冲走完才置空轴（2026-11-11 拍板口径）。
        from apscheduler.executors.asyncio import AsyncIOExecutor
        from apscheduler.triggers.interval import IntervalTrigger

        from app.plugin.module_xinlan.resource.beam_event_driver import beam_lifecycle_job

        # 协程任务必须挂 AsyncIOExecutor；默认 threadpool 只会拿到未 await 的协程（不执行）。
        beam_executor = "xinlan_beam_async"
        if beam_executor not in SchedulerUtil.get_scheduler()._executors:
            SchedulerUtil.get_scheduler().add_executor(AsyncIOExecutor(), alias=beam_executor)
        SchedulerUtil.get_scheduler().add_job(
            beam_lifecycle_job,
            trigger=IntervalTrigger(minutes=5, timezone="Asia/Shanghai"),
            id="beam_lifecycle_sync",
            name="织轴生命周期事件驱动",
            executor=beam_executor,
            replace_existing=True,
        )
        log.info("🧵 织轴生命周期事件驱动已登记（每 5 分钟：Oracle 凭据 + APS 时间轴）")

        # 设备执行状态快照：原始 stg 表扫描只在后台做，页面负荷查询直读快照。
        from datetime import datetime, timedelta, timezone

        from app.plugin.module_xinlan.schedule.machine_execution import machine_execution_refresh_job

        snapshot_executor = "xinlan_machine_execution_async"
        if snapshot_executor not in SchedulerUtil.get_scheduler()._executors:
            SchedulerUtil.get_scheduler().add_executor(AsyncIOExecutor(), alias=snapshot_executor)
        SchedulerUtil.get_scheduler().add_job(
            machine_execution_refresh_job,
            trigger=IntervalTrigger(minutes=10, timezone="Asia/Shanghai"),
            id="machine_execution_snapshot_refresh",
            name="设备执行状态快照刷新",
            executor=snapshot_executor,
            replace_existing=True,
            coalesce=True,
            max_instances=1,
            next_run_time=datetime.now(timezone.utc) + timedelta(seconds=30),
        )
        log.info("🏭 设备执行状态快照刷新已登记（启动 30 秒后先跑一轮，之后每 10 分钟）")

        # 导入并显示最终的启动信息面板
        from app.common.enums import EnvironmentEnum

        console_run(
            host=settings.SERVER_HOST,
            port=settings.SERVER_PORT,
            reload=settings.ENVIRONMENT == EnvironmentEnum.DEV,
            redis_ready=settings.REDIS_ENABLE,
        )
        scheduler.resume()

    except Exception as e:
        log.error(f"❌ 应用初始化失败: {e!s}")
        raise

    yield

    try:
        await import_modules_async(
            modules=settings.EVENT_LIST, desc="全局事件", app=app, status=False
        )
        log.info("✅ 全局事件模块卸载完成")

        # 关闭定时任务调度器
        from app.utils.scheduler_util import SchedulerUtil

        await SchedulerUtil.close_system_scheduler()

        # 只有在启用 Redis 时才关闭限流器
        if settings.REDIS_ENABLE:
            await FastAPILimiter.close()
            log.info("✅ 请求限制器已关闭")

        console_close()

    except Exception as e:
        log.error(f"❌ 应用关闭过程中发生错误: {e!s}")


def register_middlewares(app: FastAPI) -> None:
    """
    注册全局中间件。

    参数:
    - app (FastAPI): FastAPI 应用实例。

    返回:
    - None
    """
    for middleware in settings.MIDDLEWARE_LIST[::-1]:
        if not middleware:
            continue
        middleware = import_module(middleware, desc="中间件")
        app.add_middleware(middleware)


def register_exceptions(app: FastAPI) -> None:
    """
    统一注册异常处理器。

    参数:
    - app (FastAPI): FastAPI 应用实例。

    返回:
    - None
    """
    handle_exception(app)


def register_routers(app: FastAPI) -> None:
    """
    Register the framework API routers.

    Only common infrastructure and system/auth modules are kept in this
    permission-framework edition.
    """
    from app.api.v1.module_common import common_router
    from app.api.v1.module_system import system_router
    from app.plugin.module_admin.tasks.controller import TaskRouter
    from app.plugin.module_xinlan.customer.controller import CustomerRouter
    from app.plugin.module_xinlan.equipment.controller import EquipmentFaultRouter
    from app.plugin.module_xinlan.integration.controller import IntegrationRouter
    from app.plugin.module_xinlan.order.controller import SalesOrderRouter
    from app.plugin.module_xinlan.order_progress.controller import OrderProgressRouter
    from app.plugin.module_xinlan.process_constraint.controller import (
        ProcessConstraintRouter,
    )
    from app.plugin.module_xinlan.process_operation.controller import OperationRouter
    from app.plugin.module_xinlan.process_route.controller import ProcessRouteRouter
    from app.plugin.module_xinlan.production_batch.controller import ProductionBatchRouter
    from app.plugin.module_xinlan.readiness.controller import ReadinessRouter
    from app.plugin.module_xinlan.resource.controller import ResourceRouter
    from app.plugin.module_xinlan.schedule.controller import ScheduleRouter
    from app.plugin.module_xinlan.yarn.controller import YarnRouter
    if settings.REDIS_ENABLE:
        limiter = Depends(RateLimiter(times=50, seconds=10))
        app.include_router(common_router, dependencies=[limiter])
        app.include_router(system_router, dependencies=[limiter])
        app.include_router(TaskRouter, prefix="/admin", dependencies=[limiter])
        app.include_router(CustomerRouter, prefix="/xinlan", dependencies=[limiter])
        app.include_router(EquipmentFaultRouter, prefix="/xinlan", dependencies=[limiter])
        app.include_router(SalesOrderRouter, prefix="/xinlan", dependencies=[limiter])
        app.include_router(OrderProgressRouter, prefix="/xinlan", dependencies=[limiter])
        app.include_router(ProductionBatchRouter, prefix="/xinlan", dependencies=[limiter])
        app.include_router(YarnRouter, prefix="/xinlan", dependencies=[limiter])
        # 必须先于 ProcessRouteRouter 注册：其 GET /{route_id} 会遮蔽 GET /capacity-matrix（首匹配即返回 422）。
        app.include_router(ProcessConstraintRouter, prefix="/xinlan", dependencies=[limiter])
        app.include_router(ProcessRouteRouter, prefix="/xinlan", dependencies=[limiter])
        app.include_router(OperationRouter, prefix="/xinlan", dependencies=[limiter])
        app.include_router(ResourceRouter, prefix="/xinlan", dependencies=[limiter])
        app.include_router(ReadinessRouter, prefix="/xinlan", dependencies=[limiter])
        app.include_router(ScheduleRouter, prefix="/xinlan", dependencies=[limiter])
        app.include_router(IntegrationRouter, prefix="/xinlan", dependencies=[limiter])

    else:
        app.include_router(common_router)
        app.include_router(system_router)
        app.include_router(TaskRouter, prefix="/admin")
        app.include_router(CustomerRouter, prefix="/xinlan")
        app.include_router(EquipmentFaultRouter, prefix="/xinlan")
        app.include_router(SalesOrderRouter, prefix="/xinlan")
        app.include_router(OrderProgressRouter, prefix="/xinlan")
        app.include_router(ProductionBatchRouter, prefix="/xinlan")
        app.include_router(YarnRouter, prefix="/xinlan")
        # 必须先于 ProcessRouteRouter 注册：其 GET /{route_id} 会遮蔽 GET /capacity-matrix（首匹配即返回 422）。
        app.include_router(ProcessConstraintRouter, prefix="/xinlan")
        app.include_router(ProcessRouteRouter, prefix="/xinlan")
        app.include_router(OperationRouter, prefix="/xinlan")
        app.include_router(ResourceRouter, prefix="/xinlan")
        app.include_router(ReadinessRouter, prefix="/xinlan")
        app.include_router(ScheduleRouter, prefix="/xinlan")
        app.include_router(IntegrationRouter, prefix="/xinlan")


def register_files(app: FastAPI) -> None:
    """
    注册静态资源挂载和文件相关配置。

    参数:
    - app (FastAPI): FastAPI 应用实例。

    返回:
    - None
    """
    # 挂载静态文件目录
    if settings.STATIC_ENABLE:
        # 确保日志目录存在
        settings.STATIC_ROOT.mkdir(parents=True, exist_ok=True)
        app.mount(
            path=settings.STATIC_URL,
            app=StaticFiles(directory=settings.STATIC_ROOT),
            name=settings.STATIC_DIR,
        )

    # 挂载 SSO 集成开发文档
    from app.config.path_conf import BASE_DIR

    SSO_DOC_PATH = BASE_DIR.parent / "SSO集成开发文档.md"
    IMAGES_PATH = BASE_DIR.parent / "imges"

    # 挂载图片目录为静态文件
    if IMAGES_PATH.exists():
        app.mount("/sso-doc/imges", StaticFiles(directory=str(IMAGES_PATH)), name="sso-doc-imges")

    @app.get("/sso-doc", include_in_schema=False)
    async def get_sso_doc():
        if SSO_DOC_PATH.exists():
            return FileResponse(str(SSO_DOC_PATH), media_type="text/markdown; charset=utf-8", filename="SSO集成开发文档.md")
        return HTMLResponse("<h1>❌ SSO集成开发文档未找到</h1>", status_code=404)

    @app.get("/sso-doc/content", include_in_schema=False)
    async def get_sso_doc_content():
        if SSO_DOC_PATH.exists():
            content = SSO_DOC_PATH.read_text(encoding="utf-8")
            # 将本地图片绝对路径替换为后端静态资源 URL
            content = re.sub(
                r'!\[([^\]]*)\]\([^)]*[\\/]imges[\\/]([^)]+)\)',
                r'![\1](/sso-doc/imges/\2)',
                content,
            )
            return {"code": 200, "msg": "success", "content": content}
        return {"code": 404, "msg": "文档未找到", "content": ""}


def reset_api_docs(app: FastAPI) -> None:
    """
    使用本地静态资源自定义 API 文档页面（Swagger UI 与 ReDoc）。

    参数:
    - app (FastAPI): FastAPI 应用实例。

    返回:
    - None
    """

    @app.get(settings.DOCS_URL, include_in_schema=False)
    async def custom_swagger_ui_html() -> HTMLResponse:
        return get_swagger_ui_html(
            openapi_url=str(app.root_path) + str(app.openapi_url),
            title=app.title + " - Swagger UI",
            oauth2_redirect_url=app.swagger_ui_oauth2_redirect_url,
            swagger_js_url=settings.SWAGGER_JS_URL,
            swagger_css_url=settings.SWAGGER_CSS_URL,
            swagger_favicon_url=settings.FAVICON_URL,
        )

    @app.get(str(app.swagger_ui_oauth2_redirect_url), include_in_schema=False)
    async def swagger_ui_redirect():
        return get_swagger_ui_oauth2_redirect_html()

    @app.get(settings.REDOC_URL, include_in_schema=False)
    async def custom_redoc_html():
        return get_redoc_html(
            openapi_url=str(app.root_path) + str(app.openapi_url),
            title=app.title + " - ReDoc",
            redoc_js_url=settings.REDOC_JS_URL,
            redoc_favicon_url=settings.FAVICON_URL,
        )


async def _init_oauth_expire_notice_template(app: FastAPI) -> None:
    """
    初始化 OAuth 到期邮件通知模板（如不存在则创建）
    用户需在管理后台自行配置 SMTP 发件信息
    """
    from sqlalchemy import select, update

    from app.api.v1.module_system.notice_template.model import NoticeTemplateModel
    from app.core.database import async_db_session

    try:
        async with async_db_session() as db:
            # 查询现有模板
            stmt = select(NoticeTemplateModel).where(
                NoticeTemplateModel.name == "oauth_expire_notice"
            )
            result = await db.execute(stmt)
            exist = result.scalar_one_or_none()

            if exist:
                if exist.type != "email":
                    # 升级为 email 类型
                    stmt_upd = (
                        update(NoticeTemplateModel)
                        .where(NoticeTemplateModel.id == exist.id)
                        .values(
                            type="email",
                            title="OAuth应用授权到期通知",
                            content=(
                                "您好，您的应用「{{app_name}}」使用授权已到期"
                                "（到期时间：{{expires_time}}），"
                                "请尽快联系相关管理人员处理。"
                            ),
                            description="OAuth客户端到期邮件通知模板，"
                            "变量：app_name(应用名称), expires_time(到期时间)",
                        )
                    )
                    await db.execute(stmt_upd)
                    await db.commit()
                    log.info("✅ 通知模板已升级为 email 类型: oauth_expire_notice")
                else:
                    log.info("ℹ️  通知模板已存在: oauth_expire_notice，跳过创建")
            else:
                template = NoticeTemplateModel(
                    name="oauth_expire_notice",
                    type="email",
                    title="OAuth应用授权到期通知",
                    content=(
                        "您好，您的应用「{{app_name}}」使用授权已到期"
                        "（到期时间：{{expires_time}}），"
                        "请尽快联系相关管理人员处理。"
                    ),
                    description="OAuth客户端到期邮件通知模板，"
                    "变量：app_name(应用名称), expires_time(到期时间)",
                    status="0",
                )
                db.add(template)
                await db.flush()
                await db.commit()
                log.info("✅ 通知模板创建成功: oauth_expire_notice (email)")
    except Exception as e:
        log.warning(f"⚠️ 通知模板初始化失败: {e!s}")
