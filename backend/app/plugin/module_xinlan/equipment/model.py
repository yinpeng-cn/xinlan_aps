from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import MappedBase


class WorkshopModel(MappedBase):
    """车间名称，用于把设备记录展示为“车间 / 设备”。"""

    __tablename__ = "xinlan_workshop"
    __table_args__ = {"schema": "public"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    workshop_code: Mapped[str] = mapped_column(String(64), nullable=False)
    workshop_name: Mapped[str] = mapped_column(String(128), nullable=False)


class MachineModel(MappedBase):
    """设备主数据，事实来源未来为 ERP/MES。"""

    __tablename__ = "xinlan_machine"
    __table_args__ = {"schema": "public"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_name: Mapped[str] = mapped_column(String(64), nullable=False)
    machine_code: Mapped[str] = mapped_column(String(64), nullable=False)
    machine_name: Mapped[str] = mapped_column(String(128), nullable=False)
    workshop_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    production_line_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    machine_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    machine_model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # 标准产能 = 机台理论值（车速 × 60 × 24），单位见 capacity_unit
    batch_capacity: Mapped[Decimal | None] = mapped_column(Numeric(18, 3), nullable=True)
    # 产能矩阵当前值（米/日）：有实绩为 Σ米 ÷ Σ小时 × 24；无实绩时回落标准产能
    actual_capacity: Mapped[Decimal | None] = mapped_column(Numeric(18, 3), nullable=True)
    # actual / standard_fallback / missing，用于区分真实实绩和标准回落值
    actual_capacity_source: Mapped[str | None] = mapped_column(String(32), nullable=True)
    capacity_unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    priority_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    source_system: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EquipmentFaultModel(MappedBase):
    """ERP/MES 同步的设备故障记录。"""

    __tablename__ = "xinlan_equipment_fault"
    __table_args__ = {"schema": "public"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_name: Mapped[str] = mapped_column(String(64), nullable=False)
    fault_no: Mapped[str] = mapped_column(String(64), nullable=False)
    machine_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    fault_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expected_recover_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    actual_recover_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    severity: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    fault_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ResourceCalendarModel(MappedBase):
    """设备日历中的非工作时窗，例如保养、维修和锁机。"""

    __tablename__ = "xinlan_resource_calendar"
    __table_args__ = {"schema": "public"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    resource_type: Mapped[str] = mapped_column(String(32), nullable=False)
    resource_code: Mapped[str] = mapped_column(String(64), nullable=False)
    calendar_type: Mapped[str] = mapped_column(String(32), nullable=False)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    shift_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    shift_template_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    inherit_parent: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    reason: Mapped[str | None] = mapped_column(String(512), nullable=True)
    source_system: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    created_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    updated_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    version: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ScheduleTaskModel(MappedBase):
    """已排程任务，用于计算设备停机影响。"""

    __tablename__ = "xinlan_schedule_task"
    __table_args__ = {"schema": "public"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    task_no: Mapped[str] = mapped_column(String(64), nullable=False)
    plan_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    batch_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    process_operation_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    machine_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    beam_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    # 按台账口径倒算的织轴需求根数，以及本次实际锁定的全部织轴 id（第一根同时写 beam_id）。
    beam_demand_qty: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    beam_ids: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    # 钢筘按规格数量管理；保留在任务上用于页面、重算和审计回显。
    reed_specification: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reed_required_qty: Mapped[Decimal] = mapped_column(
        Numeric(18, 3), nullable=False, server_default=text("1")
    )
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    lock_state: Mapped[str] = mapped_column(String(20), nullable=False)
    sequence_no: Mapped[int] = mapped_column(Integer, nullable=False)
    warning_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    updated_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    version: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ShiftTemplateModel(MappedBase):
    """车间班次模板：同一模板可被多个车间/设备日历引用。"""

    __tablename__ = "xinlan_shift_template"
    __table_args__ = {"schema": "public"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    template_code: Mapped[str] = mapped_column(String(64), nullable=False)
    template_name: Mapped[str] = mapped_column(String(128), nullable=False)
    shifts: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    # NULL 仅用于保留升级前没有适用范围信息的旧模板。
    scope_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    dye_machine_codes: Mapped[list] = mapped_column(
        JSON, nullable=False, default=list, server_default=text("'[]'::json")
    )
    # 旧版误把“染色线”保存成车间编码；保留字段供旧客户端兼容，新版以
    # scope_code + dye_machine_codes 为准。
    dye_workshop_codes: Mapped[list] = mapped_column(
        JSON, nullable=False, default=list, server_default=text("'[]'::json")
    )
    loom_type_quantities: Mapped[list] = mapped_column(
        JSON, nullable=False, default=list, server_default=text("'[]'::json")
    )
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    updated_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    version: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ScheduleTaskSegmentModel(MappedBase):
    """一个逻辑排产任务在多个班次中的实际生产片段。"""

    __tablename__ = "xinlan_schedule_task_segment"
    __table_args__ = {"schema": "public"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    task_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    segment_no: Mapped[int] = mapped_column(Integer, nullable=False)
    machine_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    processing_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    shift_template_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ScheduleTaskBatchModel(MappedBase):
    """任务-生产批次多对多关联。

    普通任务一条任务服务一个批次；合缸共享染色任务一条任务服务多个尾量
    批次，quantity 记录该成员批次在合缸任务中占用的数量。
    """

    __tablename__ = "xinlan_schedule_task_batch"
    __table_args__ = (
        UniqueConstraint("task_id", "batch_id", name="uk_xinlan_schedule_task_batch"),
        {"schema": "public"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    task_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    batch_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    created_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
