from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, DateTime, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import MappedBase


class ProductionOrderModel(MappedBase):
    """生产订单只读映射，用于给批次确认页面补充订单信息。"""

    __tablename__ = "xinlan_production_order"
    __table_args__ = {"schema": "public"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    production_order_no: Mapped[str] = mapped_column(String(64), nullable=False)
    sales_order_line_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    quantity_unit: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    confirmed_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ProductionBatchModel(MappedBase):
    """生产批次表映射；确认操作只更新表中已有的状态审计字段。"""

    __tablename__ = "xinlan_production_batch"
    __table_args__ = {"schema": "public"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    batch_no: Mapped[str] = mapped_column(String(64), nullable=False)
    production_order_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    route_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    material_ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    actual_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    actual_finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    updated_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    version: Mapped[int | None] = mapped_column(Integer, nullable=True)
