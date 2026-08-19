from datetime import datetime
from decimal import Decimal

from fastapi import Query
from pydantic import BaseModel, Field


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
    frozen: Decimal = Decimal("0")
    bad: Decimal = Decimal("0")
    customer: Decimal = Decimal("0")
    reserved: Decimal = Decimal("0")
    demand7: Decimal = Decimal("0")
    demand14: Decimal = Decimal("0")
    demand30: Decimal = Decimal("0")
    safety: Decimal = Decimal("0")
    daily: Decimal = Decimal("0")
    leftover: Decimal = Decimal("0")
    lead: int = 7
    update: str | None = None
    supplyScope: str = "general"
    # 前端详情弹窗需要订单号、成品名、预计领用日等字段，使用对象而非位置数组更不容易写错。
    orders: list[dict] = Field(default_factory=list)
    history: list[Decimal] = Field(default_factory=list)


class YarnTransitOutSchema(BaseModel):
    """采购待到列表，字段名直接适配原前端。"""

    id: int
    po: str
    line: str | None = None
    code: str
    supplier: str | None = None
    qty: Decimal
    received: Decimal = Decimal("0")
    eta: str
    latestDate: str
    status: str = "shipping"
    supplyScope: str = "general"
    orderNo: str | None = None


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
    purchaseOrderNo: str | None = ""
    documentDate: str | None = ""
    generatedAt: str | None = None
    operator: str = "system"
    code: str
    name: str
    spec: str | None = None
    type: str = "both"
    source: str = "后端采购需求"
    horizon: int = 14
    demand: Decimal = Decimal("0")
    gap: Decimal = Decimal("0")
    qty: Decimal = Decimal("0")
    received: Decimal = Decimal("0")
    supplier: str | None = None
    unitPrice: Decimal = Decimal("20")
    amount: Decimal = Decimal("0")
    expectedDate: str
    latestDate: str
    orderDate: str | None = None
    status: str = "draft"
    urgency: str = "normal"
    remark: str | None = None


class PurchasePlanUpsertSchema(BaseModel):
    """前端生成或修改采购计划时提交的数据。"""

    plan_no: str | None = Field(default=None, description="采购计划号")
    material_code: str = Field(..., min_length=1, description="纱线编码")
    demand: Decimal = Field(default=0, ge=0, description="毛需求量")
    available_qty: Decimal = Field(default=0, ge=0, description="可用库存")
    shortage_qty: Decimal = Field(default=0, ge=0, description="缺口数量")
    suggested_purchase_qty: Decimal = Field(..., gt=0, description="建议采购数量")
    required_at: datetime | None = Field(default=None, description="最迟到货时间")
    status: str = Field(default="draft", description="前端计划状态")
    source: str | None = Field(default=None, description="计划来源")


class PurchasePlanUpdateSchema(BaseModel):
    """只修改前端实际传入的采购计划字段。"""

    status: str | None = Field(default=None, description="前端计划状态")
    suggested_purchase_qty: Decimal | None = Field(default=None, gt=0, description="建议采购数量")
    shortage_qty: Decimal | None = Field(default=None, ge=0, description="缺口数量")
    received_qty: Decimal | None = Field(default=None, ge=0, description="已到货数量")
    required_at: datetime | None = Field(default=None, description="最迟到货时间")


class PurchaseReceiptCreateSchema(BaseModel):
    """仓库确认到货时提交的数据。

    这不是普通的编辑采购计划：它会同时增加已到货数量和库存批次。
    """

    quantity: Decimal = Field(..., gt=0, description="本次实际到货数量")
    warehouse_code: str = Field(default="YARN-RECEIVING", min_length=1, max_length=64, description="入库仓库")
    location_code: str = Field(default="RECEIVING-01", min_length=1, max_length=64, description="入库库位")


class YarnDashboardOutSchema(BaseModel):
    """纱线大模块一次性加载所需数据。"""

    materials: list[YarnInventoryOutSchema]
    transits: list[YarnTransitOutSchema]
    leftovers: list[LeftoverYarnOutSchema]
    purchasePlans: list[PurchasePlanOutSchema]
