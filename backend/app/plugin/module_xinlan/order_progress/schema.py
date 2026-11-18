from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class OrderProgressStageSchema(BaseModel):
    """订单穿透时展示的一道生产环节。"""

    model_config = ConfigDict(from_attributes=True)

    stage: str
    progress: Decimal = Field(ge=0, le=100)
    status: str
    planned_qty: Decimal = Field(ge=0)
    completed_qty: Decimal = Field(ge=0)


class OrderProgressOutSchema(BaseModel):
    """订单进度列表和详情共用的返回结构。"""

    model_config = ConfigDict(from_attributes=True)

    sales_order_id: int
    order: str
    order_remark: str | None = None
    dye_process: str = "印染"
    production_order_id: int | None = None
    mo: str | None = None
    production_order_count: int = Field(default=0, ge=0)
    customer: str | None = None
    product: str | None = None
    qty: Decimal = Field(ge=0)
    # 客户要求量保留销售订单明细口径；进度主分母使用生产订单量 qty。
    customer_qty: Decimal = Field(default=Decimal("0"), ge=0)
    due: date
    order_date: date | None = None
    material: str
    material_shortage_qty: Decimal = Field(ge=0)
    material_received_qty: Decimal = Field(ge=0)
    dye: Decimal = Field(ge=0, le=100)
    weave: Decimal = Field(ge=0, le=100)
    ship: Decimal = Field(ge=0)
    progress: Decimal = Field(ge=0, le=100)
    progress_text: str
    progress_state: str
    actual_report_count: int = Field(ge=0)
    status: str
    risk: str
    risk_text: str
    stage: str
    material_state: str
    material_text: str
    source_note: str
    stages: list[OrderProgressStageSchema] = Field(default_factory=list)
    batches: list[dict] = Field(default_factory=list)
    updated_at: datetime | None = None


class OrderProgressQuerySchema(BaseModel):
    """列表筛选条件。"""

    sales_order_no: str | None = None
    status: str | None = None
    risk: str | None = None
