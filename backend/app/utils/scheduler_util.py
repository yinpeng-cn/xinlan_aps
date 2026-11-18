"""
任务调度工具类 - 封装 APScheduler 调度器管理
"""

from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from apscheduler.events import (
    EVENT_JOB_ADDED,
    EVENT_JOB_ERROR,
    EVENT_JOB_EXECUTED,
    EVENT_JOB_MISSED,
    EVENT_JOB_REMOVED,
    JobEvent,
    JobExecutionEvent,
)
from apscheduler.job import Job
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy.engine import make_url

from app.config.setting import settings
from app.core.logger import log


class SchedulerUtil:
    """
    任务调度工具类

    提供 APScheduler 的封装，支持：
    - 异步调度器管理
    - 任务增删改查
    - 任务状态控制（暂停/恢复）
    - 任务执行监听
    - 持久化到数据库
    """

    _scheduler: AsyncIOScheduler | None = None
    _initialized: bool = False

    @classmethod
    async def init_system_scheduler(cls, *, paused: bool = False) -> AsyncIOScheduler:
        """
        初始化系统调度器

        返回:
            AsyncIOScheduler: 调度器实例
        """
        if cls._initialized and cls._scheduler:
            return cls._scheduler

        try:
            # 配置 jobstores - 使用数据库存储（SCHEDULER_JOBSTORE_URL 可指向独立库，避免同库多实例互删任务）
            jobstore_url = make_url(settings.SCHEDULER_JOBSTORE_URL or settings.DB_URI)
            database = jobstore_url.database
            if (
                jobstore_url.get_backend_name() == "sqlite"
                and database
                and database != ":memory:"
                and not database.startswith("file:")
            ):
                Path(database).parent.mkdir(parents=True, exist_ok=True)

            jobstores = {
                "default": {
                    "type": "sqlalchemy",
                    "url": jobstore_url,
                    "tablename": "apscheduler_jobs",
                }
            }

            # 配置 executors
            # AsyncIOScheduler 必须使用 asyncio executor 执行协程任务。
            # 原来配置 threadpool 后，async def 任务会在工作线程中只创建
            # coroutine 对象而不 await，日志持续出现 coroutine was never awaited。
            executors = {"default": {"type": "asyncio"}}

            # 配置 job defaults
            job_defaults = {
                "coalesce": True,  # 合并错过的任务
                "max_instances": 1,  # 同一任务同时只能运行一个实例
                "misfire_grace_time": 3600,  # 错过任务宽限时间（秒）
            }

            # 创建调度器
            cls._scheduler = AsyncIOScheduler(
                jobstores=jobstores,
                executors=executors,
                job_defaults=job_defaults,
                timezone="Asia/Shanghai",
            )

            # 添加事件监听
            cls._scheduler.add_listener(
                cls._on_job_event,
                EVENT_JOB_ADDED | EVENT_JOB_REMOVED | EVENT_JOB_EXECUTED | EVENT_JOB_ERROR | EVENT_JOB_MISSED,
            )

            # 启动调度器
            cls._scheduler.start(paused=paused)
            cls._initialized = True

            log.info("✅ 定时任务调度器初始化完成")
            return cls._scheduler

        except Exception as e:
            log.error(f"❌ 定时任务调度器初始化失败: {e!s}")
            raise

    @classmethod
    async def close_system_scheduler(cls) -> None:
        """
        关闭系统调度器
        """
        if cls._scheduler and cls._initialized:
            try:
                cls._scheduler.shutdown(wait=True)
                cls._initialized = False
                cls._scheduler = None
                log.info("✅ 定时任务调度器已关闭")
            except Exception as e:
                log.error(f"❌ 定时任务调度器关闭失败: {e!s}")
                raise

    @classmethod
    def get_scheduler(cls) -> AsyncIOScheduler:
        """
        获取调度器实例

        返回:
            AsyncIOScheduler: 调度器实例

        异常:
            RuntimeError: 调度器未初始化
        """
        if not cls._scheduler or not cls._initialized:
            raise RuntimeError("调度器未初始化，请先调用 init_system_scheduler()")
        return cls._scheduler

    @classmethod
    def add_cron_job(
        cls,
        func: Callable,
        job_id: str,
        cron_expression: str,
        args: tuple | None = None,
        kwargs: dict | None = None,
        name: str | None = None,
        description: str | None = None,
        replace_existing: bool = True,
    ) -> Job:
        """
        添加 Cron 定时任务

        参数:
            func: 任务函数
            job_id: 任务唯一标识
            cron_expression: Cron 表达式 (6位: 秒 分 时 日 月 周)
            args: 位置参数
            kwargs: 关键字参数
            name: 任务名称
            description: 任务描述
            replace_existing: 是否替换已存在的任务

        返回:
            Job: 任务对象
        """
        scheduler = cls.get_scheduler()

        # 解析 Cron 表达式
        cron_parts = cron_expression.split()
        if len(cron_parts) != 6:
            raise ValueError("Cron 表达式必须是6位: 秒 分 时 日 月 周")

        trigger = CronTrigger(
            second=cron_parts[0],
            minute=cron_parts[1],
            hour=cron_parts[2],
            day=cron_parts[3],
            month=cron_parts[4],
            day_of_week=cron_parts[5],
            timezone="Asia/Shanghai",
        )

        job = scheduler.add_job(
            func=func,
            trigger=trigger,
            id=job_id,
            name=name or job_id,
            args=args or (),
            kwargs=kwargs or {},
            replace_existing=replace_existing,
        )

        log.info(f"✅ 添加定时任务成功: {job_id}")
        return job

    @classmethod
    def add_interval_job(
        cls,
        func: Callable,
        job_id: str,
        seconds: int = 0,
        minutes: int = 0,
        hours: int = 0,
        days: int = 0,
        args: tuple | None = None,
        kwargs: dict | None = None,
        name: str | None = None,
        replace_existing: bool = True,
    ) -> Job:
        """
        添加间隔任务

        参数:
            func: 任务函数
            job_id: 任务唯一标识
            seconds/minutes/hours/days: 间隔时间
            args: 位置参数
            kwargs: 关键字参数
            name: 任务名称
            replace_existing: 是否替换已存在的任务

        返回:
            Job: 任务对象
        """
        scheduler = cls.get_scheduler()

        trigger = IntervalTrigger(
            seconds=seconds,
            minutes=minutes,
            hours=hours,
            days=days,
            timezone="Asia/Shanghai",
        )

        job = scheduler.add_job(
            func=func,
            trigger=trigger,
            id=job_id,
            name=name or job_id,
            args=args or (),
            kwargs=kwargs or {},
            replace_existing=replace_existing,
        )

        log.info(f"✅ 添加间隔任务成功: {job_id}")
        return job

    @classmethod
    def add_once_job(
        cls,
        func: Callable,
        job_id: str,
        run_date: datetime,
        args: tuple | None = None,
        kwargs: dict | None = None,
        name: str | None = None,
        replace_existing: bool = True,
    ) -> Job:
        """
        添加一次性任务

        参数:
            func: 任务函数
            job_id: 任务唯一标识
            run_date: 执行时间
            args: 位置参数
            kwargs: 关键字参数
            name: 任务名称
            replace_existing: 是否替换已存在的任务

        返回:
            Job: 任务对象
        """
        scheduler = cls.get_scheduler()

        trigger = DateTrigger(run_date=run_date, timezone="Asia/Shanghai")

        job = scheduler.add_job(
            func=func,
            trigger=trigger,
            id=job_id,
            name=name or job_id,
            args=args or (),
            kwargs=kwargs or {},
            replace_existing=replace_existing,
        )

        log.info(f"✅ 添加一次性任务成功: {job_id}")
        return job

    @classmethod
    def remove_job(cls, job_id: str) -> bool:
        """
        删除任务

        参数:
            job_id: 任务ID

        返回:
            bool: 是否成功
        """
        try:
            scheduler = cls.get_scheduler()
            scheduler.remove_job(job_id)
            log.info(f"✅ 删除任务成功: {job_id}")
            return True
        except Exception as e:
            log.error(f"❌ 删除任务失败 {job_id}: {e!s}")
            return False

    @classmethod
    def pause_job(cls, job_id: str) -> bool:
        """
        暂停任务

        参数:
            job_id: 任务ID

        返回:
            bool: 是否成功
        """
        try:
            scheduler = cls.get_scheduler()
            scheduler.pause_job(job_id)
            log.info(f"✅ 暂停任务成功: {job_id}")
            return True
        except Exception as e:
            log.error(f"❌ 暂停任务失败 {job_id}: {e!s}")
            return False

    @classmethod
    def resume_job(cls, job_id: str) -> bool:
        """
        恢复任务

        参数:
            job_id: 任务ID

        返回:
            bool: 是否成功
        """
        try:
            scheduler = cls.get_scheduler()
            scheduler.resume_job(job_id)
            log.info(f"✅ 恢复任务成功: {job_id}")
            return True
        except Exception as e:
            log.error(f"❌ 恢复任务失败 {job_id}: {e!s}")
            return False

    @classmethod
    def run_job(cls, job_id: str) -> bool:
        """
        立即执行任务

        参数:
            job_id: 任务ID

        返回:
            bool: 是否成功
        """
        try:
            scheduler = cls.get_scheduler()
            job = scheduler.get_job(job_id)
            if not job:
                log.error(f"❌ 任务不存在: {job_id}")
                return False

            # 修改任务触发器为立即执行
            scheduler.modify_job(job_id, next_run_time=datetime.now())
            log.info(f"✅ 立即执行任务: {job_id}")
            return True
        except Exception as e:
            log.error(f"❌ 立即执行任务失败 {job_id}: {e!s}")
            return False

    @classmethod
    def get_job(cls, job_id: str) -> dict | None:
        """
        获取任务详情

        参数:
            job_id: 任务ID

        返回:
            dict: 任务信息
        """
        try:
            scheduler = cls.get_scheduler()
            job = scheduler.get_job(job_id)
            if not job:
                return None
            return cls._job_to_dict(job)
        except Exception as e:
            log.error(f"❌ 获取任务失败 {job_id}: {e!s}")
            return None

    @classmethod
    def list_jobs(cls) -> list[dict]:
        """
        获取所有任务列表

        返回:
            list: 任务信息列表
        """
        try:
            scheduler = cls.get_scheduler()
            jobs = scheduler.get_jobs()
            return [cls._job_to_dict(job) for job in jobs]
        except Exception as e:
            log.error(f"❌ 获取任务列表失败: {e!s}")
            return []

    @classmethod
    def modify_job(
        cls,
        job_id: str,
        cron_expression: str | None = None,
        args: tuple | None = None,
        kwargs: dict | None = None,
        name: str | None = None,
    ) -> bool:
        """
        修改任务

        参数:
            job_id: 任务ID
            cron_expression: 新的 Cron 表达式
            args: 新的位置参数
            kwargs: 新的关键字参数
            name: 新的任务名称

        返回:
            bool: 是否成功
        """
        try:
            scheduler = cls.get_scheduler()

            modify_kwargs: dict[str, Any] = {}

            if name:
                modify_kwargs["name"] = name
            if args is not None:
                modify_kwargs["args"] = args
            if kwargs is not None:
                modify_kwargs["kwargs"] = kwargs

            # 修改触发器
            if cron_expression:
                cron_parts = cron_expression.split()
                if len(cron_parts) != 6:
                    raise ValueError("Cron 表达式必须是6位: 秒 分 时 日 月 周")

                trigger = CronTrigger(
                    second=cron_parts[0],
                    minute=cron_parts[1],
                    hour=cron_parts[2],
                    day=cron_parts[3],
                    month=cron_parts[4],
                    day_of_week=cron_parts[5],
                    timezone="Asia/Shanghai",
                )
                modify_kwargs["trigger"] = trigger

            scheduler.modify_job(job_id, **modify_kwargs)
            log.info(f"✅ 修改任务成功: {job_id}")
            return True

        except Exception as e:
            log.error(f"❌ 修改任务失败 {job_id}: {e!s}")
            return False

    @classmethod
    def _job_to_dict(cls, job: Job) -> dict:
        """
        将 Job 对象转换为字典

        参数:
            job: Job 对象

        返回:
            dict: 任务信息字典
        """
        trigger = job.trigger

        # 获取触发器信息
        trigger_info = {}
        if isinstance(trigger, CronTrigger):
            trigger_info = {
                "type": "cron",
                "expression": f"{trigger.fields[0]} {trigger.fields[1]} {trigger.fields[2]} {trigger.fields[3]} {trigger.fields[4]} {trigger.fields[5]}",
            }
        elif isinstance(trigger, IntervalTrigger):
            trigger_info = {
                "type": "interval",
                "interval": str(trigger.interval),
            }
        elif isinstance(trigger, DateTrigger):
            trigger_info = {
                "type": "date",
                "run_date": trigger.run_date.isoformat() if trigger.run_date else None,
            }

        return {
            "id": job.id,
            "name": job.name,
            "func": job.func_ref,
            "args": list(job.args) if job.args else [],
            "kwargs": dict(job.kwargs) if job.kwargs else {},
            "trigger": trigger_info,
            "next_run_time": job.next_run_time.isoformat() if job.next_run_time else None,
            "pending": job.pending,
        }

    @classmethod
    def _on_job_event(cls, event: JobEvent) -> None:
        """
        任务事件监听回调

        参数:
            event: 事件对象
        """
        if isinstance(event, JobExecutionEvent):
            if event.exception:
                log.error(f"❌ 任务执行失败 {event.job_id}: {event.exception}")
            else:
                log.info(f"✅ 任务执行成功 {event.job_id}")
        elif event.code == EVENT_JOB_MISSED:
            log.warning(f"⚠️ 任务错过执行 {event.job_id}")
        elif event.code == EVENT_JOB_ADDED:
            log.debug(f"📝 任务已添加 {event.job_id}")
        elif event.code == EVENT_JOB_REMOVED:
            log.debug(f"🗑️ 任务已删除 {event.job_id}")


# 示例任务函数（用于测试）
async def example_task(message: str = "Hello") -> None:
    """
    示例任务 - 打印日志

    参数:
        message: 消息内容
    """
    log.info(f"🚀 示例任务执行: {message} - {datetime.now().isoformat()}")
