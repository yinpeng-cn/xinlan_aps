from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field, BeforeValidator, model_validator


# 兼容营销系统返回的日期字符串（YYYY-MM-DD 或 YYYY-MM-DDTHH:MM:SS）
FlexibleDate = Annotated[
    date,
    BeforeValidator(lambda v: date.fromisoformat(str(v)[:10]) if v else None),
]


class SalesOrderLineOutSchema(BaseModel):
    """订单明细返回给前端的格式。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: str
    tenant_name: str
    sales_order_id: int
    line_no: int
    product_id: int
    color_code: str | None = None
    quantity: Decimal
    quantity_unit: str
    planning_due_date: date | None = None
    status: str
    created_time: datetime
    updated_time: datetime
    created_id: int | None = None
    updated_id: int | None = None
    version: int


class SalesOrderOutSchema(BaseModel):
    """订单主表返回格式，包含订单明细。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: str
    tenant_name: str
    sales_order_no: str
    customer_id: int
    customer_name: str | None = None
    order_date: date
    promised_date: date
    promised_at: datetime | None = None
    priority_level: int
    status: str
    source_system: str | None = None
    source_version: str | None = None
    remark: str | None = None
    created_time: datetime
    updated_time: datetime
    created_id: int | None = None
    updated_id: int | None = None
    version: int
    # 列表页只显示数量，不需要把所有明细完整展开。
    line_count: int = 0
    lines: list[SalesOrderLineOutSchema] = Field(default_factory=list)


class SalesOrderQueryParam:  # noqa: B903 - FastAPI 通过 Depends 收集查询参数
    """订单列表筛选条件。"""

    def __init__(
        self,
        sales_order_no: str | None = Query(default=None, description="订单号"),
        customer_id: int | None = Query(default=None, description="客户 ID"),
        status: str | None = Query(default=None, description="订单状态"),
    ) -> None:
        self.sales_order_no = sales_order_no
        self.customer_id = customer_id
        self.status = status


class SalesOrderLineCreateSchema(BaseModel):
    """新增订单明细。"""

    line_no: int = Field(..., ge=1, description="明细序号")
    product_id: int = Field(..., ge=1, description="产品 ID")
    color_code: str | None = Field(default=None, description="颜色编码")
    quantity: Decimal = Field(..., gt=0, description="订单数量")
    quantity_unit: str = Field(default="M", min_length=1, description="数量单位")
    status: str = Field(default="PENDING", min_length=1, description="明细状态")


class SalesOrderLineUpdateSchema(BaseModel):
    """修改订单明细，只更新实际传入的字段。"""

    line_no: int | None = Field(default=None, ge=1, description="明细序号")
    product_id: int | None = Field(default=None, ge=1, description="产品 ID")
    color_code: str | None = Field(default=None, description="颜色编码")
    quantity: Decimal | None = Field(default=None, gt=0, description="订单数量")
    quantity_unit: str | None = Field(default=None, min_length=1, description="数量单位")
    status: str | None = Field(default=None, min_length=1, description="明细状态")


class DeliveryInput(BaseModel):
    @model_validator(mode="before")
    @classmethod
    def preserve_delivery_time(cls, values):
        if not isinstance(values, dict):
            return values
        values = dict(values)
        raw = values.get('promised_date')
        if isinstance(raw, datetime) or (isinstance(raw, str) and len(raw.strip()) > 10):
            stamp = raw if isinstance(raw, datetime) else datetime.fromisoformat(raw.strip().replace('Z', '+00:00'))
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone(timedelta(hours=8)))
            values['promised_date'] = stamp.astimezone(timezone(timedelta(hours=8))).date()
            values.setdefault('promised_at', stamp)
        if values.get('promised_at'):
            stamp = values['promised_at']
            stamp = stamp if isinstance(stamp, datetime) else datetime.fromisoformat(stamp.replace('Z', '+00:00'))
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone(timedelta(hours=8)))
            values['promised_at'] = stamp
            business_date = stamp.astimezone(timezone(timedelta(hours=8))).date()
            if values.get('promised_date') and str(values['promised_date']) != str(business_date):
                raise ValueError('交期日期与具体交期时间必须为同一北京时间日期')
            values['promised_date'] = business_date
        return values


class SalesOrderCreateSchema(DeliveryInput):
    """新增订单，订单至少包含一条明细。"""

    sales_order_no: str = Field(..., min_length=1, description="订单号")
    customer_id: int = Field(..., ge=1, description="客户 ID")
    order_date: date = Field(..., description="下单日期")
    promised_date: date = Field(..., description="承诺交期")
    promised_at: datetime | None = Field(default=None, description="具体交期时间；未提供时按交期当日北京时间零点")
    priority_level: int = Field(default=3, ge=1, le=5, description="优先级 1-5")
    status: str = Field(default="PENDING", min_length=1, description="订单状态")
    source_system: str = Field(default="MANUAL", description="数据来源")
    source_version: str = Field(default="V1", description="来源版本")
    remark: str | None = Field(default=None, description="备注")
    lines: list[SalesOrderLineCreateSchema] = Field(
        ...,
        min_length=1,
        description="订单明细",
    )


class SalesOrderUpdateSchema(DeliveryInput):
    """修改订单主信息，不允许通过主表接口修改租户字段。"""

    sales_order_no: str | None = Field(default=None, min_length=1, description="订单号")
    customer_id: int | None = Field(default=None, ge=1, description="客户 ID")
    order_date: date | None = Field(default=None, description="下单日期")
    promised_date: date | None = Field(default=None, description="承诺交期")
    promised_at: datetime | None = None
    priority_level: int | None = Field(default=None, ge=1, le=5, description="优先级")
    status: str | None = Field(default=None, min_length=1, description="订单状态")
    source_system: str | None = Field(default=None, description="数据来源")
    source_version: str | None = Field(default=None, description="来源版本")
    remark: str | None = Field(default=None, description="备注")


# ============================================================
# 营销智能推荐系统对接 schema
# ============================================================


class ProductionOrderCreateSchema(BaseModel):
    """营销系统拆出的生产订单。

    route_id 不在此 schema：route_id 不在 xinlan_production_order 表，
    工艺路线绑定走独立的 xinlan_production_order_process_binding 表。
    """

    production_order_no: str = Field(..., min_length=1, description="生产订单号")
    quantity: Decimal = Field(..., gt=0, description="生产订单数量")
    quantity_unit: str = Field(default="M", min_length=1, description="数量单位")
    status: str = Field(default="DRAFT", description="生产订单状态")


class ProductionOrderOutSchema(BaseModel):
    """生产订单返回格式。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: str
    tenant_name: str | None = None
    production_order_no: str
    sales_order_line_id: int
    quantity: Decimal
    quantity_unit: str
    status: str
    confirmed_by: int | None = None
    confirmed_at: datetime | None = None
    created_time: datetime | None = None
    updated_time: datetime | None = None
    version: int | None = None


class MarketingSplitLineSchema(BaseModel):
    """营销响应里的订单明细，嵌套拆出的生产订单。"""

    line_no: int = Field(..., ge=1, description="明细序号")
    product_id: int = Field(..., ge=1, description="产品 ID")
    color_code: str | None = Field(default=None, description="颜色编码")
    quantity: Decimal = Field(..., gt=0, description="订单数量")
    quantity_unit: str = Field(default="M", min_length=1, description="数量单位")
    status: str = Field(default="PENDING", description="明细状态")
    route_id: int | None = Field(
        default=None,
        ge=1,
        description="可选，工艺路线 ID，落库到 xinlan_production_order_process_binding",
    )
    route_version: str | None = Field(default=None, description="路线版本号")
    technical_owner_name: str | None = Field(default=None, description="技术负责人")
    production_orders: list[ProductionOrderCreateSchema] = Field(
        ...,
        min_length=1,
        description="每条明细至少拆出一个生产订单",
    )


class MarketingSplitResultSchema(BaseModel):
    """营销系统返回的完整拆单结果（mock 和真实响应共用此 schema）。"""

    sales_order_no: str = Field(..., min_length=1, description="销售订单号")
    customer_id: int = Field(..., ge=1, description="客户 ID")
    order_date: FlexibleDate = Field(..., description="下单日期")
    promised_date: FlexibleDate = Field(..., description="承诺交期")
    priority_level: int = Field(default=3, ge=1, le=5, description="优先级 1-5")
    status: str = Field(default="PENDING", description="订单状态")
    source_version: str = Field(default="V1", description="营销系统的拆单版本号")
    remark: str | None = Field(default=None, description="备注")
    lines: list[MarketingSplitLineSchema] = Field(..., min_length=1, description="订单明细")


class MarketingImportRequestSchema(BaseModel):
    """前端调用 POST /orders/import-from-marketing 时的请求体。"""

    sales_order_no: str | None = Field(default=None, min_length=1, description="单个订单号")
    order_nos: list[str] | None = Field(
        default=None, min_length=1, description="批量订单号"
    )
    force: bool = Field(
        default=False,
        description="已有批次时是否强制覆盖（默认 False 拒绝）",
    )

    @model_validator(mode="after")
    def _check_one_of(self) -> "MarketingImportRequestSchema":
        if not self.sales_order_no and not self.order_nos:
            raise ValueError("sales_order_no 与 order_nos 至少传一个")
        return self


class MarketingImportResultItemSchema(BaseModel):
    """单个订单的导入结果。"""

    sales_order_no: str
    success: bool
    mode: Literal["MOCK", "LIVE"]
    message: str
    sales_order_id: int | None = None
    line_count: int = 0
    production_order_count: int = 0


class MarketingImportResultSchema(BaseModel):
    """批量导入的总结果。"""

    items: list[MarketingImportResultItemSchema]
    total: int
    success_count: int
    failed_count: int


class OriginalOrderConfirmRequestSchema(BaseModel):
    """前端/同步侧调用 POST /orders/original-orders/confirm 时的请求体。"""

    row_ids: list[int] = Field(default_factory=list, max_length=1000, description="已成功转发的原始订单行ID")
    order_nos: list[str] = Field(
        default_factory=list,
        max_length=1000,
        description="旧客户端兼容字段；仅允许单明细订单，多明细请传row_ids",
    )


class OriginalOrderConfirmResultSchema(BaseModel):
    """批量确认已推送的结果。"""

    updated_count: int = Field(description="本次从待推送改成已推送的订单数")
    updated_order_nos: list[str] = Field(description="实际被改成已推送的订单号")
    not_found_order_nos: list[str] = Field(description="表里不存在的订单号")
