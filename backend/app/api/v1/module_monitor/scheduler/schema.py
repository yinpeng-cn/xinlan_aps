"""
任务调度模块 Schema - 请求/响应数据模型
"""

import json
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.base_schema import BaseSchema


class SchedulerBaseSchema(BaseModel):
    """任务调度基础 Schema"""

    model_config = ConfigDict(from_attributes=True)

    job_id: str = Field(..., max_length=64, description="任务ID(唯一标识)")
    job_name: str = Field(..., max_length=100, description="任务名称")
    job_group: str = Field(default="default", max_length=50, description="任务分组")
    description: str | None = Field(default=None, description="任务描述")


class SchedulerCreateSchema(SchedulerBaseSchema):
    """创建任务请求 Schema"""

    job_type: str = Field(default="cron", description="任务类型(cron/interval/once)")
    cron_expression: str | None = Field(default=None, max_length=100, description="Cron表达式(6位)")
    interval_seconds: int | None = Field(default=None, ge=1, description="间隔秒数")
    func_path: str = Field(..., max_length=200, description="执行函数路径")
    func_args: list[Any] | None = Field(default=None, description="函数参数")
    func_kwargs: dict[str, Any] | None = Field(default=None, description="函数关键字参数")

    @field_validator("job_type")
    @classmethod
    def validate_job_type(cls, v: str) -> str:
        """验证任务类型"""
        if v not in ("cron", "interval", "once"):
            raise ValueError("任务类型必须是 cron/interval/once 之一")
        return v

    @field_validator("cron_expression")
    @classmethod
    def validate_cron(cls, v: str | None, info) -> str | None:
        """验证 Cron 表达式"""
        values = info.data
        if values.get("job_type") == "cron" and not v:
            raise ValueError("cron 类型任务必须提供 cron_expression")
        if v:
            parts = v.split()
            if len(parts) != 6:
                raise ValueError("Cron 表达式必须是6位: 秒 分 时 日 月 周")
        return v

    @field_validator("interval_seconds")
    @classmethod
    def validate_interval(cls, v: int | None, info) -> int | None:
        """验证间隔时间"""
        values = info.data
        if values.get("job_type") == "interval" and not v:
            raise ValueError("interval 类型任务必须提供 interval_seconds")
        return v


class SchedulerUpdateSchema(BaseModel):
    """更新任务请求 Schema"""

    model_config = ConfigDict(from_attributes=True)

    job_name: str | None = Field(default=None, max_length=100, description="任务名称")
    job_group: str | None = Field(default=None, max_length=50, description="任务分组")
    description: str | None = Field(default=None, description="任务描述")
    cron_expression: str | None = Field(default=None, max_length=100, description="Cron表达式")
    interval_seconds: int | None = Field(default=None, ge=1, description="间隔秒数")
    func_args: list[Any] | None = Field(default=None, description="函数参数")
    func_kwargs: dict[str, Any] | None = Field(default=None, description="函数关键字参数")


class SchedulerStatusSchema(BaseModel):
    """任务状态 Schema"""

    model_config = ConfigDict(from_attributes=True)

    job_status: str = Field(..., description="任务状态(0:正常 1:暂停)")


class SchedulerOutSchema(SchedulerBaseSchema, BaseSchema):
    """任务详情响应 Schema"""

    job_type: str = Field(..., description="任务类型")
    cron_expression: str | None = Field(default=None, description="Cron表达式")
    interval_seconds: int | None = Field(default=None, description="间隔秒数")
    func_path: str = Field(..., description="执行函数路径")
    func_args: list[Any] | None = Field(default=None, description="函数参数")
    func_kwargs: dict[str, Any] | None = Field(default=None, description="函数关键字参数")
    job_status: str = Field(..., description="任务状态")
    exec_count: int = Field(default=0, description="执行次数")
    exec_success_count: int = Field(default=0, description="成功次数")
    exec_fail_count: int = Field(default=0, description="失败次数")
    last_exec_time: str | None = Field(default=None, description="最后执行时间")
    last_exec_result: str | None = Field(default=None, description="最后执行结果")
    last_exec_message: str | None = Field(default=None, description="最后执行消息")
    next_run_time: str | None = Field(default=None, description="下次执行时间")

    @field_validator("func_args", mode="before")
    @classmethod
    def parse_func_args(cls, v: Any) -> list[Any] | None:
        """将 JSON 字符串解析为列表"""
        if v is None:
            return None
        if isinstance(v, str):
            try:
                return json.loads(v)
            except json.JSONDecodeError:
                return []
        return v

    @field_validator("func_kwargs", mode="before")
    @classmethod
    def parse_func_kwargs(cls, v: Any) -> dict[str, Any] | None:
        """将 JSON 字符串解析为字典"""
        if v is None:
            return None
        if isinstance(v, str):
            try:
                return json.loads(v)
            except json.JSONDecodeError:
                return {}
        return v


class SchedulerListOutSchema(BaseModel):
    """任务列表响应 Schema"""

    model_config = ConfigDict(from_attributes=True)

    items: list[SchedulerOutSchema] = Field(default=[], description="任务列表")
    total: int = Field(default=0, description="总数")


class SchedulerLogSchema(BaseModel):
    """任务日志 Schema"""

    model_config = ConfigDict(from_attributes=True)

    job_id: str = Field(..., description="任务ID")
    job_name: str = Field(..., description="任务名称")
    exec_time: datetime = Field(..., description="执行时间")
    exec_result: str = Field(..., description="执行结果(0:成功 1:失败)")
    exec_message: str | None = Field(default=None, description="执行消息")
    exec_duration: int | None = Field(default=None, description="执行耗时(毫秒)")


class SchedulerTriggerSchema(BaseModel):
    """触发器信息 Schema"""

    model_config = ConfigDict(from_attributes=True)

    type: str = Field(..., description="触发器类型")
    expression: str | None = Field(default=None, description="Cron表达式")
    interval: str | None = Field(default=None, description="间隔时间")
    run_date: str | None = Field(default=None, description="执行时间")


class SchedulerJobInfoSchema(BaseModel):
    """APScheduler 任务信息 Schema"""

    model_config = ConfigDict(from_attributes=True)

    id: str = Field(..., description="任务ID")
    name: str = Field(..., description="任务名称")
    func: str = Field(..., description="执行函数")
    args: list[Any] = Field(default=[], description="函数参数")
    kwargs: dict[str, Any] = Field(default={}, description="函数关键字参数")
    trigger: SchedulerTriggerSchema = Field(..., description="触发器信息")
    next_run_time: str | None = Field(default=None, description="下次执行时间")
    pending: bool = Field(default=False, description="是否挂起")
