from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class ProductionBatchQuery:
    """生产批次列表筛选条件。"""

    def __init__(
        self,
        status: str | None = None,
        production_order_no: str | None = None,
    ) -> None:
        self.status = status
        self.production_order_no = production_order_no


class ProductionBatchOutSchema(BaseModel):
    id: int
    tenant_id: str
    tenant_name: str | None = None
    batch_no: str
    production_order_id: int
    production_order_no: str | None = None
    sales_order_no: str | None = None
    customer_name: str | None = None
    product_name: str | None = None
    route_id: int
    quantity: Decimal
    quantity_unit: str | None = None
    status: str
    material_shortage_qty: Decimal = Decimal("0")
    material_ready_at: datetime | None = None
    actual_started_at: datetime | None = None
    actual_finished_at: datetime | None = None
    updated_time: datetime | None = None
    version: int | None = None


class ProductionBatchConfirmSchema(BaseModel):
    """确认批次时记录操作说明；数据库当前没有单独的确认备注字段。"""

    reason: str | None = Field(default=None, max_length=512)


class ProductionBatchDraftSchema(BaseModel):
    """保存拆合缸页面的可恢复草稿，落到现有拆分方案表。"""

    quantities: list[Decimal] = Field(..., min_length=1, max_length=1000)
    capacity: Decimal | None = Field(default=None, gt=0, le=50000)
    selected_option: Literal["split", "merge", "independent", "pool", "unplanned"] | None = None
    selected_candidate_code: str | None = Field(default=None, max_length=128)
    reason: str | None = Field(default=None, max_length=512)


class ProductionBatchSyncSchema(BaseModel):
    """本地同步请求；没有外部 ERP/PLM 地址时只重新读取本地业务数据。"""

    source_system: str = Field(default="LOCAL_DATABASE", max_length=32)


class ProductionBatchPlanSchema(BaseModel):
    """确认拆合缸后生成试排链路所需的计划信息。"""

    plan_name: str = Field(default="生产批次确认后试排方案", min_length=1, max_length=128)
    reason: str | None = Field(default=None, max_length=512)
