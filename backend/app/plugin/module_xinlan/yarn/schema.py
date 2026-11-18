from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field, field_validator


class YarnQueryParam:
    """纱线页面的通用查询条件。"""

    def __init__(
        self,
        keyword: str | None = Query(default=None, description="纱线编码、名称或规格"),
        status: str | None = Query(default=None, description="业务状态"),
    ) -> None:
        self.keyword = keyword
        self.status = status


class YarnInventoryOutSchema(BaseModel):
    """返回给原 V3.3.21 前端的库存预警数据格式。"""

    material_id: int
    code: str
    name: str
    spec: str | None = None
    type: str = "both"
    supplier: str | None = None
    stock: Decimal = Decimal("0")
    usableStock: Decimal = Decimal("0")
    stockRecorded: bool = False
    returnedStock: Decimal = Decimal("0")
    unavailableStock: Decimal = Decimal("0")
    materialInfoComplete: bool = True
    frozen: Decimal = Decimal("0")
    bad: Decimal = Decimal("0")
    customer: Decimal = Decimal("0")
    reserved: Decimal = Decimal("0")
    pickedTotal: Decimal = Decimal("0")
    demand7: Decimal = Decimal("0")
    demand14: Decimal = Decimal("0")
    demand30: Decimal = Decimal("0")
    purchaseSupply7: Decimal = Decimal("0")
    purchaseSupply14: Decimal = Decimal("0")
    purchaseSupply30: Decimal = Decimal("0")
    safety: Decimal = Decimal("0")
    daily: Decimal = Decimal("0")
    leftover: Decimal = Decimal("0")
    lead: int = 7
    policyVersion: int = 0
    safetyOverride: Decimal | None = None
    policyLogs: list[dict] = Field(default_factory=list)
    update: str | None = None
    supplyScope: str = "general"
    # 前端详情弹窗需要订单号、成品名、预计领用日等字段，使用对象而非位置数组更不容易写错。
    orders: list[dict] = Field(default_factory=list)
    history: list[Decimal] = Field(default_factory=list)
    supplierSuggestions: list[str] = Field(default_factory=list)


class YarnTransitOutSchema(BaseModel):
    """采购待到列表，字段名直接适配原前端。"""

    id: int
    po: str
    line: str | None = None
    code: str
    supplier: str | None = None
    qty: Decimal
    remaining: Decimal = Decimal('0')
    received: Decimal = Decimal("0")
    eta: str | None
    latestDate: str | None
    status: str = "shipping"
    delayed: bool = False
    supplyScope: str = "general"
    orderNo: str | None = None
    batches: list[dict] = Field(default_factory=list)
    plansStale: bool = False
    arrivalConfirmed: bool = False


class PurchaseArrivalBatchSchema(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_date: date
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=3)


class PurchaseArrivalPlansSchema(BaseModel):
    model_config = ConfigDict(extra='forbid')
    revision: str = Field(min_length=64, max_length=64)
    batches: list[PurchaseArrivalBatchSchema] = Field(min_length=1, max_length=100)


class LeftoverYarnOutSchema(BaseModel):
    """筒脚料库存列表，字段名直接适配原前端。"""

    id: int
    no: str
    code: str
    qty: Decimal
    result: str = "合格"
    available: Decimal
    snapshotAt: str | None = None
    order: str | None = None


class PurchasePlanOutSchema(BaseModel):
    """采购计划管理列表，字段名直接适配原前端。"""

    id: int | None = None
    planNo: str
    purchaseOrderNo: str | None = None
    documentDate: str | None = None
    generatedAt: str | None = None
    operator: str | None = None
    code: str
    name: str
    spec: str | None = None
    type: str = "both"
    source: str | None = None
    horizon: int | None = None
    demand: Decimal = Decimal("0")
    gap: Decimal = Decimal("0")
    qty: Decimal = Decimal("0")
    received: Decimal = Decimal("0")
    supplier: str | None = None
    unitPrice: Decimal | None = None
    amount: Decimal | None = None
    expectedDate: str | None = None
    latestDate: str | None = None
    orderDate: str | None = None
    status: str = "draft"
    urgency: str | None = None
    remark: str | None = None
    version: int = 1
    changeLogs: list[dict] = Field(default_factory=list)
    deliverySchedules: list[dict] = Field(default_factory=list)
    receipts: list[dict] = Field(default_factory=list)
    supplierSuggestions: list[str] = Field(default_factory=list)

    isErpLinked: bool = False
    receiptEvidenceMissing: bool = False
    sourceDetails: list[dict] = Field(default_factory=list)
    sourceRequestNumbers: list[str] = Field(default_factory=list)
    contractNumbers: list[str] = Field(default_factory=list)
    documentDateKind: str | None = None
    sourceCreatedAt: str | None = None
    requirementDate: str | None = None
    quantityKind: str | None = None
    sourceUnpurchasedQty: Decimal | None = None
    priceKind: str | None = None
    sourceWarnings: list[str] = Field(default_factory=list)


class DeliveryScheduleSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    date: date
    qty: Decimal = Field(gt=0, max_digits=18, decimal_places=3)
    # Echo permitted for round trips; the database value remains authoritative.
    received_qty: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=3)


class PurchaseEditableSchema(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    delivery_schedules: list[DeliveryScheduleSchema] | None = Field(default=None, max_length=100)
    supplier_code: str | None = Field(default=None, min_length=1, max_length=64)
    unit_price: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=4)
    horizon: int | None = Field(default=None, gt=0, le=365)
    source: str | None = Field(default=None, max_length=128)
    urgency: Literal["normal", "urgent"] | None = None
    remark: str | None = Field(default=None, max_length=2000)


class PurchasePlanUpsertSchema(PurchaseEditableSchema):
    # A supplied number identifies an existing plan only. New numbers always come from the server.
    plan_no: str | None = Field(default=None, min_length=1, max_length=64)
    material_code: str = Field(min_length=1, max_length=64)
    demand: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=3)
    available_qty: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=3)
    shortage_qty: Decimal = Field(default=Decimal("0"), ge=0, max_digits=18, decimal_places=3)
    suggested_purchase_qty: Decimal = Field(gt=0, max_digits=18, decimal_places=3)
    required_at: datetime | None = None
    status: Literal["draft"] = "draft"
    version: int | None = Field(default=None, ge=1)


class PurchasePlanUpdateSchema(PurchaseEditableSchema):
    status: Literal["draft", "submitted", "ordered", "overdue", "partial", "received", "cancelled"] | None = None
    suggested_purchase_qty: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=3)
    shortage_qty: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=3)
    # Compatibility: an unchanged echo is allowed, but quantities can only change through receipts.
    received_qty: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=3)
    required_at: datetime | None = None
    purchase_order_no: str | None = Field(default=None, min_length=1, max_length=64)
    document_date: date | None = None
    version: int | None = Field(default=None, ge=1)


class PurchaseReceiptCreateSchema(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=3)
    warehouse_code: str = Field(min_length=1, max_length=64)
    location_code: str = Field(min_length=1, max_length=64)
    request_id: UUID

    quality_status: Literal["QUALIFIED", "PENDING", "UNQUALIFIED"]
    receipt_no: str = Field(min_length=1, max_length=64)
    received_at: datetime
    lot_no: str | None = Field(default=None, min_length=1, max_length=64)
    schedule_id: UUID

    @field_validator("received_at")
    @classmethod
    def explicit_timezone(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("received_at must include timezone")
        if value > datetime.now(timezone.utc):
            raise ValueError("received_at cannot be in the future")
        return value


class YarnDashboardOutSchema(BaseModel):
    """纱线大模块一次性加载所需数据。"""

    materials: list[YarnInventoryOutSchema]
    transits: list[YarnTransitOutSchema]
    leftovers: list[LeftoverYarnOutSchema]
    purchasePlans: list[PurchasePlanOutSchema]
    # 与库存预警页同源的净缺口汇总，供产线监控直接复用，避免前端另算一套口径。
    summary: dict[str, dict[str, Decimal | int]] = Field(default_factory=dict)
