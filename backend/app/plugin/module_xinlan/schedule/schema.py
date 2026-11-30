from datetime import date, datetime
from typing import Literal

from fastapi import Query
from pydantic import AwareDatetime, BaseModel, Field, model_validator


def parse_plan_ids(raw: str | None, limit: int = 100) -> list[int]:
    """把逗号分隔的 plan_ids 解析成去重后的正整数列表，非法片段忽略。"""
    ids: list[int] = []
    for part in str(raw or "").split(","):
        token = part.strip()
        if token.isdigit():
            value = int(token)
            if value > 0 and value not in ids:
                ids.append(value)
    return ids[:limit]


class ScheduleQuery:  # noqa: B903 - FastAPI 通过 Depends 收集查询参数
    """计划排产列表的筛选条件。"""

    def __init__(
        self,
        plan_id: int | None = Query(default=None, description="排产方案 ID"),
        plan_ids: str | None = Query(
            default=None, description="排产方案 ID 列表，逗号分隔；用于跨方案汇总视图"
        ),
        status: str | None = Query(default=None, description="方案或任务状态"),
        workshop: str | None = Query(default=None, description="织造或染色"),
        include: str | None = Query(default=None, description="附加数据，目前支持 dye_resources"),
    ) -> None:
        self.plan_id = plan_id
        self.plan_ids = plan_ids
        self.status = status
        self.workshop = workshop
        self.include = include

    def plan_id_list(self, limit: int = 100) -> list[int]:
        return parse_plan_ids(self.plan_ids, limit)


class ScheduleGenerateSchema(BaseModel):
    """生成试排方案的输入；算法结果必须由后端实际写入方案表。"""

    plan_name: str = Field(default="开发环境试排方案", min_length=1, max_length=128)
    data_watermark: str | None = Field(default=None, max_length=64)
    production_order_no: str | None = Field(default=None, max_length=64)
    # 多订单联合排产：一次请求把选中订单的全部批次排进同一个方案，
    # 合缸成员扩展只做一次，避免按订单循环生成导致共享批次重复排产。
    production_order_nos: list[str] = Field(default_factory=list, max_length=64)
    # 局部重排时优先按批次收窄范围；为空时保持按订单联合排产。
    batch_ids: list[int] = Field(default_factory=list, max_length=256)
    schedule_start_date: date | None = Field(default=None, description="生产最早开工日期（北京时间），从当天可用工作时段起排，备纱、整经按实际生产时间倒算")
    dye_workshop_code: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        description="生产批次确认时为片染或束染工序选择的适配车间编码",
    )


class ScheduleConfirmSchema(BaseModel):
    reason: str | None = Field(default=None, max_length=512)
    # 单独正式排产：只确认勾选链路的任务。空列表=整方案确认（旧行为）。
    # 合缸共享任务按整条任务锁定，勾选缸内任一成员即锁定该共享任务。
    batch_ids: list[int] = Field(default_factory=list, max_length=256)


class ScheduleDispatchReceiptSchema(BaseModel):
    batch_nos: list[str] = Field(..., min_length=1, max_length=256)


class ScheduleLockSchema(BaseModel):
    reason: str | None = Field(default=None, max_length=512)


class ScheduleUnlockBatchSchema(BaseModel):
    """一次事务解锁同一方案中的多个正式任务。"""

    task_ids: list[int] = Field(..., min_length=1, max_length=256)
    reason: str = Field(..., min_length=1, max_length=512)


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


class ScheduleManualAdjustItem(ScheduleAdjustSchema):
    start_at: AwareDatetime | None = None
    end_at: AwareDatetime | None = None
    machine_code: str | None = Field(default=None, max_length=64)
    task_id: int = Field(..., gt=0)
    expected_version: int = Field(..., ge=0)
    reason: str = Field(default="人工调整", min_length=1, max_length=512)


class ScheduleManualAdjustBatchSchema(BaseModel):
    items: list[ScheduleManualAdjustItem] = Field(..., min_length=1, max_length=256)
    reason: str = Field(..., min_length=1, max_length=512)

    @model_validator(mode="after")
    def validate_items(self):
        self.reason = self.reason.strip()
        if not self.reason or len({item.task_id for item in self.items}) != len(self.items):
            raise ValueError("必须填写调整原因，任务不能重复")
        return self


class ScheduleInsertAnalysisSchema(BaseModel):
    """插单试算参数；只计算建议，不会写入正式排产数据。"""

    batch_id: int = Field(..., gt=0, description="待插入的生产批次 ID")
    quantity: float | None = Field(default=None, gt=0, description="插单数量，默认使用批次数量")
    earliest_start: datetime | None = Field(default=None, description="最早允许开工时间")
    due_at: datetime | None = Field(default=None, description="要求完成时间")
    priority: Literal["GRADE", "HARD_DUE"] = Field(
        default="GRADE",
        description="交期额度档：GRADE 按客户等级允许延期天数放宽，HARD_DUE 硬卡承诺交期不放宽",
    )
    remark: str | None = Field(default=None, max_length=500, description="业务说明，仅用于操作日志留痕")

    @model_validator(mode="after")
    def validate_due(self) -> "ScheduleInsertAnalysisSchema":
        if self.earliest_start and self.due_at and self.due_at <= self.earliest_start:
            raise ValueError("要求完成时间必须晚于最早开工时间")
        return self


class MachineLoadQuery:  # noqa: B903 - FastAPI 通过 Depends 收集查询参数
    """设备负荷计算条件，默认覆盖当前时刻之后 14 天。"""

    def __init__(
        self,
        plan_id: int | None = Query(default=None, description="排产方案 ID；传入后只统计该方案任务"),
        plan_ids: str | None = Query(
            default=None, description="排产方案 ID 列表，逗号分隔；与联动排产总览同口径，优先于 plan_id"
        ),
        from_at: datetime | None = Query(default=None, description="统计开始时间"),
        to_at: datetime | None = Query(default=None, description="统计结束时间"),
    ) -> None:
        self.plan_id = plan_id
        self.plan_ids = plan_ids
        self.from_at = from_at
        self.to_at = to_at

    def plan_id_list(self, limit: int = 100) -> list[int]:
        return parse_plan_ids(self.plan_ids, limit)


class MesReceiptSchema(BaseModel):
    dispatch_no: str = Field(min_length=1, max_length=64)
    receipt_no: str = Field(min_length=1, max_length=100)
    source: str = Field(min_length=1, max_length=100)
    stage: Literal['YARN','WARP']
    status: Literal['PENDING','IN_PROGRESS','COMPLETED','FAILED']
    actual_at: AwareDatetime
    message: str = Field(default='', max_length=1000)

    @model_validator(mode='after')
    def validate_receipt_identity(self) -> 'MesReceiptSchema':
        for name in ('dispatch_no', 'receipt_no', 'source'):
            value = getattr(self, name).strip()
            if not value:
                raise ValueError(f'{name}不能为空')
            setattr(self, name, value)
        if self.actual_at > datetime.now(self.actual_at.tzinfo):
            raise ValueError('回执实际时间不能晚于当前时间')
        return self
