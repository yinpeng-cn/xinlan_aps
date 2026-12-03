from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator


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


class ProductionBatchWithdrawSchema(BaseModel):
    """撤回指定生产订单；plan_id 和 batch_ids 兼容旧客户端。"""

    plan_id: int | None = Field(default=None, gt=0)
    batch_ids: list[int] | None = Field(default=None, min_length=1, max_length=256)
    reason: str = Field(..., min_length=1, max_length=512)

    @field_validator("batch_ids")
    @classmethod
    def validate_batch_ids(cls, value: list[int] | None) -> list[int] | None:
        if value is not None and (any(batch_id <= 0 for batch_id in value) or len(set(value)) != len(value)):
            raise ValueError("批次 ID 必须为正数且不能重复")
        return value

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("必须填写撤回原因")
        return value


class ProductionBatchSyncSchema(BaseModel):
    """本地同步请求；没有外部 ERP/PLM 地址时只重新读取本地业务数据。"""

    source_system: str = Field(default="LOCAL_DATABASE", max_length=32)


class ProductionBatchPlanSchema(BaseModel):
    """确认拆合缸后生成试排链路所需的计划信息。"""

    plan_name: str = Field(default="生产批次确认后试排方案", min_length=1, max_length=128)
    reason: str | None = Field(default=None, max_length=512)
    tail_option: str | None = Field(default=None, max_length=32)
    merge_proposal_id: int | None = Field(default=None, gt=0)
    # 页面允许计划员在本轮方案中覆盖产品资源映射的参考单批容量；
    # 该值只作用于本次拆合缸确认，不修改产品主数据。
    batch_capacity: Decimal | None = Field(default=None, gt=0, le=50000)
    schedule_qty: Decimal | None = Field(default=None, ge=0)
    dye_workshop_code: str | None = Field(default=None, min_length=1, max_length=64)
