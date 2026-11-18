from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Date, DateTime, Integer, JSON, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import MappedBase


class ProductionOrderModel(MappedBase):
    """生产订单映射，营销系统拉取时由 order 模块写入。"""

    __tablename__ = "xinlan_production_order"
    __table_args__ = {"schema": "public", "comment": "Xinlan 生产订单"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    production_order_no: Mapped[str] = mapped_column(String(64), nullable=False)
    sales_order_line_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    quantity_unit: Mapped[str] = mapped_column(String(16), nullable=False)
    # 云端拆单为该生产订单指定的排产交期；不覆盖销售订单/ERP原始交期。
    planning_due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    confirmed_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    updated_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    version: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ProductionBatchModel(MappedBase):
    """生产批次表映射；确认操作只更新表中已有的状态审计字段。"""

    __tablename__ = "xinlan_production_batch"
    __table_args__ = {"schema": "public"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_plan_no: Mapped[str | None] = mapped_column(String(128), nullable=True)
    batch_no: Mapped[str] = mapped_column(String(64), nullable=False)
    production_order_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    route_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    # 订单工艺卡确定的原纱快照。链路首次生成时写入，后续正式排产和重算均沿用。
    selected_yarns: Mapped[list | None] = mapped_column(JSON, nullable=True)
    yarn_selection_fixed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    material_ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    actual_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    actual_finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    updated_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    version: Mapped[int | None] = mapped_column(Integer, nullable=True)
