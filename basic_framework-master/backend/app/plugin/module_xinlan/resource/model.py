from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, DateTime, Integer, Numeric, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import MappedBase


class BeamModel(MappedBase):
    """织轴台账，对应 public.xinlan_beam。"""

    __tablename__ = "xinlan_beam"
    __table_args__ = {"schema": "public"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    beam_code: Mapped[str] = mapped_column(String(64), nullable=False)
    asset_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    beam_type: Mapped[str] = mapped_column(String(32), nullable=False)
    specification: Mapped[str | None] = mapped_column(String(128), nullable=True)
    capacity: Mapped[Decimal | None] = mapped_column(Numeric(18, 3), nullable=True)
    capacity_unit: Mapped[str | None] = mapped_column(String(16), nullable=True)
    width: Mapped[Decimal | None] = mapped_column(Numeric(18, 3), nullable=True)
    workshop_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    current_workshop_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    location_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    is_universal: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    compatible_machine_types: Mapped[list | None] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    # ERP 档案列（源 X_ZHIZAOZHIZHOUGUANLI）：迁移同步刷新，页面可改但下次同步以 ERP 为准
    beam_no: Mapped[str | None] = mapped_column(String(50), nullable=True)
    dye_lot_no: Mapped[str | None] = mapped_column(String(50), nullable=True)
    total_warp_ends: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dye_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    business_person_name: Mapped[str | None] = mapped_column(String(60), nullable=True)
    source_order_no: Mapped[str | None] = mapped_column(String(120), nullable=True)
    contract_no: Mapped[str | None] = mapped_column(String(300), nullable=True)
    product_no: Mapped[str | None] = mapped_column(String(20), nullable=True)
    inbound_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    outbound_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    remark: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # 运行时占用列：只有排产/MES 写入，未排产的轴一律为空
    current_machine_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    current_batch_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    expected_off_machine_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    actual_off_machine_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expected_return_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    actual_return_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    occupancy_cycle_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    cycle_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    actual_event_cycle_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    occupancy_is_outsourced: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    last_actual_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_lifecycle_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    turnover_buffer_minutes: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    created_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    updated_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    version: Mapped[int | None] = mapped_column(nullable=True)


class CombModel(MappedBase):
    """钢筘台账，对应 public.xinlan_comb。"""

    __tablename__ = "xinlan_comb"
    __table_args__ = {"schema": "public"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    comb_code: Mapped[str] = mapped_column(String(64), nullable=False)
    comb_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    specification: Mapped[str | None] = mapped_column(String(128), nullable=True)
    width: Mapped[Decimal | None] = mapped_column(Numeric(18, 3), nullable=True)
    workshop_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    location_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    created_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    updated_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    version: Mapped[int | None] = mapped_column(nullable=True)
    # 库存数量列（清洗脚本 15_clean_resource_master.sql 写入）：库存总量、数采在机数量
    # default 与 server_default 同时给：新增钢筘走 POST /reeds 时 flush 后要立刻回显，
    # 只靠 server_default 会在异步会话里触发懒加载。
    inventory_qty: Mapped[Decimal] = mapped_column(Numeric(18, 3), default=Decimal("1"), nullable=False, server_default=text("1"))
    in_machine_qty: Mapped[Decimal] = mapped_column(Numeric(18, 3), default=Decimal("0"), nullable=False, server_default=text("0"))
    turnover_buffer_minutes: Mapped[int] = mapped_column(Integer, default=0, nullable=False, server_default=text("0"))
