from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, DateTime, Integer, Numeric, String, Text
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
    batch_capacity: Mapped[Decimal | None] = mapped_column(Numeric(18, 3), nullable=True)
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
