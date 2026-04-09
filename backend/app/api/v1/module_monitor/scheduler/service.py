"""
任务调度模块 Service - 业务逻辑层
"""

import importlib
import json
from datetime import datetime
from typing import Any, Callable

from app.api.v1.module_monitor.scheduler.crud import SchedulerCRUD
from app.api.v1.module_monitor.scheduler.model import SysScheduler
from app.api.v1.module_monitor.scheduler.schema import (
    SchedulerCreateSchema,
    SchedulerJobInfoSchema,
    SchedulerListOutSchema,
    SchedulerOutSchema,
    SchedulerUpdateSchema,
)
from app.api.v1.module_system.auth.schema import AuthSchema
from app.core.exceptions import CustomException
from app.core.logger import log
from app.utils.cron_util import CronUtil
from app.utils.scheduler_util import SchedulerUtil


class SchedulerService:
    """任务调度业务层"""

    def __init__(self, auth: AuthSchema) -> None:
        """
        初始化

        参数:
            auth: 认证信息
        """
        self.auth = auth
        self.crud = SchedulerCRUD(auth)

    async def list_schedulers_service(
        self,
        offset: int,
        limit: int,
        job_name: str | None = None,
        job_group: str | None = None,
        job_status: str | None = None,
    ) -> SchedulerListOutSchema:
        """
        获取任务列表

        参数:
            offset: 偏移量
            limit: 每页数量
            job_name: 任务名称（模糊查询）
            job_group: 任务分组
            job_status: 任务状态

        返回:
            SchedulerListOutSchema: 任务列表
        """
        search = {}
        if job_name:
            search["job_name"] = ("like", job_name)
        if job_group:
            search["job_group"] = job_group
        if job_status:
            search["job_status"] = job_status

        result = await self.crud.page(
            offset=offset,
            limit=limit,
            order_by=[{"created_time": "desc"}],
            search=search,
            out_schema=SchedulerOutSchema,
        )

        # 获取 APScheduler 的任务信息，补充 next_run_time
        scheduler_jobs = {job["id"]: job for job in SchedulerUtil.list_jobs()}

        for item in result["items"]:
            job_info = scheduler_jobs.get(item["job_id"])
            if job_info:
                item["next_run_time"] = job_info.get("next_run_time")

        return SchedulerListOutSchema(
            items=result["items"],
            total=result["total"],
        )

    async def get_scheduler_service(self, id: int) -> SchedulerOutSchema:
        """
        获取任务详情

        参数:
            id: 任务记录ID

        返回:
            SchedulerOutSchema: 任务详情

        异常:
            CustomException: 任务不存在
        """
        scheduler = await self.crud.get(id=id)
        if not scheduler:
            raise CustomException(msg="任务不存在")

        result = SchedulerOutSchema.model_validate(scheduler).model_dump()

        # 反序列化参数
        if scheduler.func_args:
            result["func_args"] = json.loads(scheduler.func_args)
        if scheduler.func_kwargs:
            result["func_kwargs"] = json.loads(scheduler.func_kwargs)

        # 获取 APScheduler 的下次执行时间
        job_info = SchedulerUtil.get_job(scheduler.job_id)
        if job_info:
            result["next_run_time"] = job_info.get("next_run_time")

        return SchedulerOutSchema(**result)

    async def create_scheduler_service(
        self, data: SchedulerCreateSchema
    ) -> SchedulerOutSchema:
        """
        创建任务

        参数:
            data: 创建数据

        返回:
            SchedulerOutSchema: 创建的任务详情

        异常:
            CustomException: 创建失败
        """
        # 验证 Cron 表达式
        if data.job_type == "cron" and data.cron_expression:
            if not CronUtil.validate_cron_expression(data.cron_expression):
                raise CustomException(msg="Cron 表达式格式不正确")

        # 检查任务ID是否已存在
        existing = await self.crud.get_by_job_id(data.job_id)
        if existing:
            raise CustomException(msg=f"任务ID {data.job_id} 已存在")

        # 验证函数路径是否可导入
        try:
            func = self._import_function(data.func_path)
            if not callable(func):
                raise CustomException(msg=f"函数路径 {data.func_path} 不可调用")
        except ImportError as e:
            raise CustomException(msg=f"无法导入函数 {data.func_path}: {e!s}")

        # 创建数据库记录
        scheduler = await self.crud.create_scheduler(data)

        # 添加到 APScheduler
        try:
            self._add_job_to_scheduler(scheduler)
        except Exception as e:
            # 回滚数据库记录
            await self.crud.delete([scheduler.id])
            raise CustomException(msg=f"添加任务到调度器失败: {e!s}")

        log.info(f"✅ 创建任务成功: {data.job_id}")
        return await self.get_scheduler_service(scheduler.id)

    async def update_scheduler_service(
        self, id: int, data: SchedulerUpdateSchema
    ) -> SchedulerOutSchema:
        """
        更新任务

        参数:
            id: 任务记录ID
            data: 更新数据

        返回:
            SchedulerOutSchema: 更新后的任务详情

        异常:
            CustomException: 更新失败
        """
        scheduler = await self.crud.get(id=id)
        if not scheduler:
            raise CustomException(msg="任务不存在")

        # 验证 Cron 表达式
        if data.cron_expression:
            if not CronUtil.validate_cron_expression(data.cron_expression):
                raise CustomException(msg="Cron 表达式格式不正确")

        # 更新数据库记录
        updated = await self.crud.update_scheduler(id, data)

        # 更新 APScheduler 中的任务
        try:
            # 先删除旧任务
            SchedulerUtil.remove_job(scheduler.job_id)
            # 重新添加任务
            self._add_job_to_scheduler(updated)
        except Exception as e:
            raise CustomException(msg=f"更新调度器任务失败: {e!s}")

        log.info(f"✅ 更新任务成功: {scheduler.job_id}")
        return await self.get_scheduler_service(id)

    async def delete_scheduler_service(self, id: int) -> None:
        """
        删除任务

        参数:
            id: 任务记录ID

        异常:
            CustomException: 删除失败
        """
        scheduler = await self.crud.get(id=id)
        if not scheduler:
            raise CustomException(msg="任务不存在")

        # 从 APScheduler 中删除
        SchedulerUtil.remove_job(scheduler.job_id)

        # 删除数据库记录
        await self.crud.delete([id])

        log.info(f"✅ 删除任务成功: {scheduler.job_id}")

    async def pause_scheduler_service(self, id: int) -> None:
        """
        暂停任务

        参数:
            id: 任务记录ID

        异常:
            CustomException: 暂停失败
        """
        scheduler = await self.crud.get(id=id)
        if not scheduler:
            raise CustomException(msg="任务不存在")

        # 暂停 APScheduler 任务
        if not SchedulerUtil.pause_job(scheduler.job_id):
            raise CustomException(msg="暂停任务失败")

        # 更新数据库状态
        await self.crud.update_job_status(scheduler.job_id, "1")

        log.info(f"✅ 暂停任务成功: {scheduler.job_id}")

    async def resume_scheduler_service(self, id: int) -> None:
        """
        恢复任务

        参数:
            id: 任务记录ID

        异常:
            CustomException: 恢复失败
        """
        scheduler = await self.crud.get(id=id)
        if not scheduler:
            raise CustomException(msg="任务不存在")

        # 恢复 APScheduler 任务
        if not SchedulerUtil.resume_job(scheduler.job_id):
            raise CustomException(msg="恢复任务失败")

        # 更新数据库状态
        await self.crud.update_job_status(scheduler.job_id, "0")

        log.info(f"✅ 恢复任务成功: {scheduler.job_id}")

    async def run_scheduler_service(self, id: int) -> None:
        """
        立即执行任务

        参数:
            id: 任务记录ID

        异常:
            CustomException: 执行失败
        """
        scheduler = await self.crud.get(id=id)
        if not scheduler:
            raise CustomException(msg="任务不存在")

        # 立即执行
        if not SchedulerUtil.run_job(scheduler.job_id):
            raise CustomException(msg="立即执行任务失败")

        log.info(f"✅ 立即执行任务: {scheduler.job_id}")

    async def get_scheduler_jobs_service(self) -> list[SchedulerJobInfoSchema]:
        """
        获取 APScheduler 中的所有任务

        返回:
            list[SchedulerJobInfoSchema]: 任务列表
        """
        jobs = SchedulerUtil.list_jobs()
        return [SchedulerJobInfoSchema(**job) for job in jobs]

    def _import_function(self, func_path: str) -> Callable:
        """
        根据路径导入函数

        参数:
            func_path: 函数路径，如 "app.tasks.example_task"

        返回:
            Callable: 函数对象

        异常:
            ImportError: 导入失败
        """
        module_path, func_name = func_path.rsplit(".", 1)
        module = importlib.import_module(module_path)
        return getattr(module, func_name)

    def _add_job_to_scheduler(self, scheduler: SysScheduler) -> None:
        """
        将任务添加到 APScheduler

        参数:
            scheduler: 任务模型对象

        异常:
            Exception: 添加失败
        """
        # 导入函数
        func = self._import_function(scheduler.func_path)

        # 解析参数
        args = json.loads(scheduler.func_args) if scheduler.func_args else []
        kwargs = json.loads(scheduler.func_kwargs) if scheduler.func_kwargs else {}

        # 根据任务类型添加
        if scheduler.job_type == "cron":
            SchedulerUtil.add_cron_job(
                func=func,
                job_id=scheduler.job_id,
                cron_expression=scheduler.cron_expression,
                args=tuple(args),
                kwargs=kwargs,
                name=scheduler.job_name,
            )
        elif scheduler.job_type == "interval":
            SchedulerUtil.add_interval_job(
                func=func,
                job_id=scheduler.job_id,
                seconds=scheduler.interval_seconds or 60,
                args=tuple(args),
                kwargs=kwargs,
                name=scheduler.job_name,
            )
        elif scheduler.job_type == "once":
            # 一次性任务，需要指定执行时间
            run_date = datetime.now()  # 默认立即执行
            SchedulerUtil.add_once_job(
                func=func,
                job_id=scheduler.job_id,
                run_date=run_date,
                args=tuple(args),
                kwargs=kwargs,
                name=scheduler.job_name,
            )

        # 如果任务状态是暂停，则暂停
        if scheduler.job_status == "1":
            SchedulerUtil.pause_job(scheduler.job_id)


# 任务执行包装器（用于记录执行日志）
async def job_executor_wrapper(
    job_id: str,
    func: Callable,
    args: tuple,
    kwargs: dict,
) -> Any:
    """
    任务执行包装器

    包装任务执行，记录执行日志和统计

    参数:
        job_id: 任务ID
        func: 执行函数
        args: 位置参数
        kwargs: 关键字参数

    返回:
        Any: 函数执行结果
    """
    from app.core.database import async_session
    from app.api.v1.module_system.auth.schema import AuthSchema

    start_time = datetime.now()
    result = None
    error_msg = None

    try:
        # 执行函数
        if asyncio.iscoroutinefunction(func):
            result = await func(*args, **kwargs)
        else:
            result = func(*args, **kwargs)

        exec_result = "0"  # 成功
        log.info(f"✅ 任务执行成功 {job_id}")

    except Exception as e:
        exec_result = "1"  # 失败
        error_msg = str(e)
        log.error(f"❌ 任务执行失败 {job_id}: {e}")
        raise

    finally:
        # 记录执行结果到数据库
        try:
            async with async_session() as session:
                auth = AuthSchema(db=session, user=None)
                crud = SchedulerCRUD(auth)
                await crud.update_exec_result(
                    job_id=job_id,
                    result=exec_result,
                    message=error_msg,
                )
                await session.commit()
        except Exception as e:
            log.error(f"❌ 记录任务执行结果失败 {job_id}: {e}")

    return result


import asyncio
from typing import Callable
