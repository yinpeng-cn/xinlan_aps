from datetime import datetime

from fastapi import Query
from pydantic import BaseModel, Field


class EquipmentDeviceOutSchema(BaseModel):
    """APS 设备台账快照。status 为本地台账状态。"""

    id: int
    machine_code: str
    machine_name: str
    workshop_name: str | None
    status: str
    source_system: str | None
    updated_time: datetime | None


class AffectedTaskOutSchema(BaseModel):
    """受设备不可用时窗影响的排程任务。"""

    task_no: str
    status: str
    start_at: datetime
    end_at: datetime
    warning_text: str | None = None


class EquipmentFaultOutSchema(BaseModel):
    """停机页面统一使用的记录格式。"""

    record_id: str
    record_type: str
    source_no: str
    source: str
    workshop: str
    device_code: str
    device_name: str
    type: str
    status: str
    reason: str | None = None
    start_at: datetime
    expected_recover_at: datetime | None = None
    actual_recover_at: datetime | None = None
    severity: str | None = None
    last_sync_at: datetime | None = None
    affected_task_count: int = 0
    affected_tasks: list[AffectedTaskOutSchema] = Field(default_factory=list)


class EquipmentFaultSummarySchema(BaseModel):
    """页面顶部四个统计卡片。"""

    unavailable_device_count: int
    maintenance_or_repair_count: int
    pending_recovery_count: int
    affected_task_count: int
    last_sync_at: datetime | None = None


class EquipmentFaultSyncOutSchema(BaseModel):
    """本地模拟同步的结果。真实 ERP/MES 接入后替换内部实现。"""

    mode: str
    summary: EquipmentFaultSummarySchema
    records: list[EquipmentFaultOutSchema]


class EquipmentFaultQueryParam:  # noqa: B903 - FastAPI 通过 Depends 收集查询参数
    """停机记录列表筛选条件。"""

    def __init__(
        self,
        keyword: str | None = Query(default=None, description="设备、来源单号或原因"),
        workshop: str | None = Query(default=None, description="车间名称"),
        fault_type: str | None = Query(default=None, alias="type", description="停机类型"),
        status: str | None = Query(default=None, description="统一状态"),
        source: str | None = Query(default=None, description="来源系统"),
        include_recovered: bool = Query(default=True, description="是否包含已恢复历史"),
    ) -> None:
        self.keyword = keyword
        self.workshop = workshop
        self.fault_type = fault_type
        self.status = status
        self.source = source
        self.include_recovered = include_recovered
