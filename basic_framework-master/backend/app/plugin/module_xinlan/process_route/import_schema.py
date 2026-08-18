from datetime import datetime

from pydantic import BaseModel, Field


class ProcessRouteImportOperation(BaseModel):
    """JSON 导入文件中的工艺步骤。"""

    operation_code: str = Field(..., min_length=1, description="工序编码")
    seq_no: int = Field(..., ge=1, description="工序顺序")
    duration_mode: str = Field(default="BY_QUANTITY", min_length=1)
    standard_qty: float | None = Field(default=None, ge=0)
    quantity_unit: str | None = None
    standard_minutes: int = Field(..., ge=0)
    setup_minutes: int = Field(default=0, ge=0)
    changeover_minutes: int = Field(default=0, ge=0)
    min_transfer_minutes: int = Field(default=0, ge=0)
    resource_type: str = Field(default="MACHINE", min_length=1)
    can_outsource: bool = False
    outsource_lead_minutes: int | None = Field(default=None, ge=0)


class ProcessRouteImportItem(BaseModel):
    """JSON 导入文件中的工艺路线。"""

    route_code: str = Field(..., min_length=1)
    route_version: str = Field(default="V1", min_length=1)
    product_id: int
    effective_from: datetime
    effective_to: datetime | None = None
    status: str = Field(default="DRAFT", min_length=1)
    source_system: str = Field(default="FILE_IMPORT", min_length=1)
    source_version: str = Field(default="IMPORT-V1", min_length=1)
    operations: list[ProcessRouteImportOperation] = Field(..., min_length=1)


class ProcessRouteImportResult(BaseModel):
    """导入接口返回的统计结果。"""

    imported_count: int
    operation_count: int
    source: str
    import_time: datetime
