from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import JSON, BigInteger, Date, DateTime, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import MappedBase


class YarnDashboardCacheModel(MappedBase):
    """纱线看板汇总缓存；页面读取缓存，刷新任务负责重算。"""

    __tablename__ = "xinlan_yarn_dashboard_cache"
    __table_args__ = {"schema": "public"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    source_watermark: Mapped[str | None] = mapped_column(String(128), nullable=True)
    refreshed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class MaterialModel(MappedBase):
    """纱线物料主数据，对应 public.xinlan_material。"""

    __tablename__ = "xinlan_material"
    __table_args__ = {"schema": "public", "comment": "Xinlan 物料主数据"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    material_code: Mapped[str] = mapped_column(String(64), nullable=False)
    material_name: Mapped[str] = mapped_column(String(128), nullable=False)
    material_type: Mapped[str] = mapped_column(String(32), nullable=False)
    specification: Mapped[str | None] = mapped_column(String(128), nullable=True)
    quantity_unit: Mapped[str | None] = mapped_column(String(16), nullable=True)
    source_system: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    created_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    version: Mapped[int | None] = mapped_column(nullable=True)


class InventoryLotModel(MappedBase):
    """库存批次，对应 public.xinlan_inventory_lot。"""

    __tablename__ = "xinlan_inventory_lot"
    __table_args__ = {"schema": "public", "comment": "Xinlan 库存批次"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lot_no: Mapped[str] = mapped_column(String(64), nullable=False)
    source_order_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_product_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_wms_batch_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    material_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    warehouse_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    location_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    on_hand_qty: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    quality_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    snapshot_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_system: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str | None] = mapped_column(String(20), nullable=True)


class InTransitStockModel(MappedBase):
    """采购待到记录，对应 public.xinlan_in_transit_stock。"""

    __tablename__ = "xinlan_in_transit_stock"
    __table_args__ = {"schema": "public", "comment": "Xinlan 采购待到"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    shipment_no: Mapped[str] = mapped_column(String(64), nullable=False)
    purchase_order_no: Mapped[str] = mapped_column(String(64), nullable=False)
    order_no: Mapped[str | None] = mapped_column(String(255), nullable=True)
    material_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    supplier_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    expected_arrival_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    actual_received_qty: Mapped[Decimal | None] = mapped_column(Numeric(18, 3), nullable=True)
    status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    source_system: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LeftoverYarnLotModel(MappedBase):
    """筒脚料库存，对应 public.xinlan_leftover_yarn_lot。"""

    __tablename__ = "xinlan_leftover_yarn_lot"
    __table_args__ = {"schema": "public", "comment": "Xinlan 筒脚料库存"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    leftover_lot_no: Mapped[str] = mapped_column(String(64), nullable=False)
    material_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    specification: Mapped[str | None] = mapped_column(String(128), nullable=True)
    quality_level: Mapped[str | None] = mapped_column(String(32), nullable=True)
    warehouse_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    location_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    snapshot_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    source_system: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_order_no: Mapped[str | None] = mapped_column(String(255), nullable=True)


class PurchaseRequirementModel(MappedBase):
    """采购需求/采购计划建议，对应 public.xinlan_purchase_requirement。"""

    __tablename__ = "xinlan_purchase_requirement"
    __table_args__ = {"schema": "public", "comment": "Xinlan 采购需求"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    requirement_no: Mapped[str] = mapped_column(String(64), nullable=False)
    material_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    batch_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    generated_plan_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    gross_required_qty: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    available_qty: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    shortage_qty: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    suggested_purchase_qty: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    # 采购计划已实际到货的数量，页面刷新后仍需从数据库恢复。
    received_qty: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False, default=0)
    required_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    suggested_order_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    supplier_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    horizon: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source: Mapped[str | None] = mapped_column(String(128), nullable=True)
    urgency: Mapped[str | None] = mapped_column(String(32), nullable=True)
    remark: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    purchase_order_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    document_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivery_schedules: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    change_logs: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class YarnMaterialProfileModel(MappedBase):
    """纱线页面专用档案：保存经纬属性、安全库存和历史消耗。"""

    __tablename__ = "xinlan_yarn_material_profile"
    __table_args__ = {"schema": "public", "comment": "Xinlan 纱线页面档案"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    material_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    yarn_type: Mapped[str] = mapped_column(String(16), nullable=False, default="both")
    safety_stock: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False, default=0)
    daily_history: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    updated_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class YarnReservationModel(MappedBase):
    """生产计划对纱线的预占明细，供库存预警按 7/14/30 天计算。"""

    __tablename__ = "xinlan_yarn_reservation"
    __table_args__ = {"schema": "public", "comment": "Xinlan 纱线排产预占明细"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    material_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    production_order_no: Mapped[str] = mapped_column(String(64), nullable=False)
    product_name: Mapped[str] = mapped_column(String(128), nullable=False)
    yarn_usage: Mapped[str] = mapped_column(String(32), nullable=False)
    reserved_qty: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    planned_use_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)


class PurchaseReceiptModel(MappedBase):
    """Immutable idempotency ledger; committed atomically with plan and inventory."""

    __tablename__ = "xinlan_purchase_receipt"
    __table_args__ = (UniqueConstraint("tenant_id", "request_id"),
                      UniqueConstraint("tenant_id", "requirement_no", "receipt_no", "schedule_id"), {"schema": "public"})

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(32), nullable=False)
    request_id: Mapped[str] = mapped_column(String(36), nullable=False)
    requirement_no: Mapped[str] = mapped_column(String(64), nullable=False)
    receipt_no: Mapped[str] = mapped_column(String(64), nullable=False)
    schedule_id: Mapped[str] = mapped_column(String(36), nullable=False)
    quality_status: Mapped[str] = mapped_column(String(32), nullable=False)
    actual_lot_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 3), nullable=False)
    warehouse_code: Mapped[str] = mapped_column(String(64), nullable=False)
    location_code: Mapped[str] = mapped_column(String(64), nullable=False)
    lot_no: Mapped[str] = mapped_column(String(64), nullable=False)
    actor: Mapped[dict] = mapped_column(JSON, nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
