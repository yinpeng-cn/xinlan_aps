from datetime import datetime

from fastapi import Query
from pydantic import BaseModel, Field, model_validator


class ScheduleQuery:  # noqa: B903 - FastAPI 通过 Depends 收集查询参数
    """计划排产列表的筛选条件。"""

    def __init__(
        self,
        plan_id: int | None = Query(default=None, description="排产方案 ID"),
        status: str | None = Query(default=None, description="方案或任务状态"),
        workshop: str | None = Query(default=None, description="织造或染色"),
    ) -> None:
        self.plan_id = plan_id
        self.status = status
        self.workshop = workshop


class ScheduleGenerateSchema(BaseModel):
    """生成试排方案的输入；算法结果必须由后端实际写入方案表。"""

    plan_name: str = Field(default="开发环境试排方案", min_length=1, max_length=128)
    data_watermark: str | None = Field(default=None, max_length=64)


class ScheduleConfirmSchema(BaseModel):
    reason: str | None = Field(default=None, max_length=512)


class ScheduleLockSchema(BaseModel):
    reason: str | None = Field(default=None, max_length=512)


class ScheduleAdjustSchema(BaseModel):
    machine_id: int | None = None
    start_at: datetime | None = None
    end_at: datetime | None = None
    reason: str = Field(..., min_length=1, max_length=512)

    @model_validator(mode="after")
    def validate_window(self) -> "ScheduleAdjustSchema":
        if self.start_at is not None and self.end_at is not None and self.end_at <= self.start_at:
            raise ValueError("结束时间必须晚于开始时间")
        return self
