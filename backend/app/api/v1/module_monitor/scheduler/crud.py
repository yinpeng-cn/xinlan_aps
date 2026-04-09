"""
任务调度模块 CRUD - 数据访问层
"""

import json

from app.api.v1.module_monitor.scheduler.model import SysScheduler
from app.api.v1.module_monitor.scheduler.schema import SchedulerCreateSchema, SchedulerUpdateSchema
from app.api.v1.module_system.auth.schema import AuthSchema
from app.core.base_crud import CRUDBase


class SchedulerCRUD(CRUDBase[SysScheduler, SchedulerCreateSchema, SchedulerUpdateSchema]):
    """任务调度数据层"""

    def __init__(self, auth: AuthSchema) -> None:
        """
        初始化

        参数:
            auth: 认证信息
        """
        super().__init__(model=SysScheduler, auth=auth)

    async def get_by_job_id(self, job_id: str) -> SysScheduler | None:
        """
        根据任务ID获取任务

        参数:
            job_id: 任务ID

        返回:
            SysScheduler | None: 任务对象
        """
        return await self.get(job_id=job_id)

    async def create_scheduler(self, data: SchedulerCreateSchema) -> SysScheduler:
        """
        创建任务

        参数:
            data: 创建数据

        返回:
            SysScheduler: 创建的任务对象
        """
        obj_dict = data.model_dump()

        # 序列化参数
        if data.func_args is not None:
            obj_dict["func_args"] = json.dumps(data.func_args, ensure_ascii=False)
        if data.func_kwargs is not None:
            obj_dict["func_kwargs"] = json.dumps(data.func_kwargs, ensure_ascii=False)

        return await self.create(obj_dict)

    async def update_scheduler(
        self, id: int, data: SchedulerUpdateSchema
    ) -> SysScheduler:
        """
        更新任务

        参数:
            id: 任务记录ID
            data: 更新数据

        返回:
            SysScheduler: 更新后的任务对象
        """
        obj_dict = data.model_dump(exclude_unset=True)

        # 序列化参数
        if "func_args" in obj_dict and obj_dict["func_args"] is not None:
            obj_dict["func_args"] = json.dumps(obj_dict["func_args"], ensure_ascii=False)
        if "func_kwargs" in obj_dict and obj_dict["func_kwargs"] is not None:
            obj_dict["func_kwargs"] = json.dumps(
                obj_dict["func_kwargs"], ensure_ascii=False
            )

        return await self.update(id, obj_dict)

    async def update_exec_result(
        self,
        job_id: str,
        result: str,
        message: str | None = None,
    ) -> None:
        """
        更新任务执行结果

        参数:
            job_id: 任务ID
            result: 执行结果(0:成功 1:失败)
            message: 执行消息
        """
        from datetime import datetime

        scheduler = await self.get_by_job_id(job_id)
        if not scheduler:
            return

        # 更新统计
        scheduler.exec_count += 1
        if result == "0":
            scheduler.exec_success_count += 1
        else:
            scheduler.exec_fail_count += 1

        scheduler.last_exec_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        scheduler.last_exec_result = result
        scheduler.last_exec_message = message

        await self.auth.db.flush()

    async def update_job_status(self, job_id: str, status: str) -> None:
        """
        更新任务状态

        参数:
            job_id: 任务ID
            status: 状态(0:正常 1:暂停)
        """
        scheduler = await self.get_by_job_id(job_id)
        if not scheduler:
            return

        scheduler.job_status = status
        await self.auth.db.flush()
