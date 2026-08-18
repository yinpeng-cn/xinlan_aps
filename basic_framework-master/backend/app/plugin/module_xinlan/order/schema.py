from datetime import date, datetime
from decimal import Decimal

from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field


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


class SalesOrderCreateSchema(BaseModel):
    """新增订单，订单至少包含一条明细。"""

    sales_order_no: str = Field(..., min_length=1, description="订单号")
    customer_id: int = Field(..., ge=1, description="客户 ID")
    order_date: date = Field(..., description="下单日期")
    promised_date: date = Field(..., description="承诺交期")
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


class SalesOrderUpdateSchema(BaseModel):
    """修改订单主信息，不允许通过主表接口修改租户字段。"""

    sales_order_no: str | None = Field(default=None, min_length=1, description="订单号")
    customer_id: int | None = Field(default=None, ge=1, description="客户 ID")
    order_date: date | None = Field(default=None, description="下单日期")
    promised_date: date | None = Field(default=None, description="承诺交期")
    priority_level: int | None = Field(default=None, ge=1, le=5, description="优先级")
    status: str | None = Field(default=None, min_length=1, description="订单状态")
    source_system: str | None = Field(default=None, description="数据来源")
    source_version: str | None = Field(default=None, description="来源版本")
    remark: str | None = Field(default=None, description="备注")
