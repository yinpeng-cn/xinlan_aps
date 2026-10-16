from datetime import date, datetime
from decimal import Decimal

from fastapi import Query
from pydantic import BaseModel, Field


class ResourceQuery:  # noqa: B903 - FastAPI 通过 Depends 收集查询参数
    """三个资源页面共用的关键字、状态和车间筛选条件。"""

    def __init__(
        self,
        keyword: str | None = Query(default=None, description="编号、规格或位置"),
        status: str | None = Query(default=None, description="资源状态"),
        workshop_id: int | None = Query(default=None, description="车间 ID"),
        view: str | None = Query(default=None, description="列表视图：slim 仅返回注册表/表格列"),
        beam_ids: str | None = Query(default=None, description="按织轴台账 ID 过滤，逗号分隔"),
    ) -> None:
        self.keyword = keyword
        self.status = status
        self.workshop_id = workshop_id
        self.view = view
        self.beam_ids = beam_ids


class OccupancyQuery:  # noqa: B903 - FastAPI 通过 Depends 收集查询参数
    """占用计划按业务周查询，缺省为当周（周一）。"""

    def __init__(
        self,
        week_start: date | None = Query(default=None, description="周起始日（周一），缺省为当周"),
    ) -> None:
        self.week_start = week_start


class CalendarQuery:  # noqa: B903 - FastAPI 通过 Depends 收集查询参数
    def __init__(
        self,
        resource_code: str | None = Query(default=None, description="资源或车间编码"),
        start_at: datetime | None = Query(default=None, description="开始时间"),
        end_at: datetime | None = Query(default=None, description="结束时间"),
        calendar_type: str | None = Query(default=None, description="日历类型"),
    ) -> None:
        self.resource_code = resource_code
        self.start_at = start_at
        self.end_at = end_at
        self.calendar_type = calendar_type


class CalendarCreate(BaseModel):
    resource_type: str = Field(default="WORKSHOP", min_length=1)
    resource_code: str = Field(..., min_length=1)
    calendar_type: str = Field(default="WORK")
    start_at: datetime
    end_at: datetime | None = None
    shift_name: str | None = None
    shift_template_id: int | None = None
    inherit_parent: bool = True
    reason: str | None = None
    source_system: str = "MANUAL"
    source_version: str = "V1"
    status: str = "ACTIVE"


class CalendarUpdate(BaseModel):
    calendar_type: str | None = None
    start_at: datetime | None = None
    end_at: datetime | None = None
    shift_name: str | None = None
    shift_template_id: int | None = None
    inherit_parent: bool | None = None
    reason: str | None = None
    status: str | None = None


class ShiftTemplateCreate(BaseModel):
    template_code: str = Field(..., min_length=1, max_length=64)
    template_name: str = Field(..., min_length=1, max_length=128)
    shifts: list[dict] = Field(default_factory=list)
    active: bool = True


class ShiftTemplateUpdate(BaseModel):
    template_code: str | None = Field(default=None, min_length=1, max_length=64)
    template_name: str | None = Field(default=None, min_length=1, max_length=128)
    shifts: list[dict] | None = None
    active: bool | None = None


class BeamCreate(BaseModel):
    beam_code: str = Field(..., min_length=1)
    beam_type: str = Field(..., min_length=1)
    specification: str | None = None
    capacity: Decimal | None = Field(default=None, ge=0)
    capacity_unit: str = "M"
    width: Decimal | None = Field(default=None, ge=0)
    workshop_id: int | None = None
    location_code: str | None = None
    status: str = "AVAILABLE"
    is_universal: bool = False
    compatible_machine_types: list[str] = Field(default_factory=list)
    beam_no: str | None = None
    dye_lot_no: str | None = None
    total_warp_ends: int | None = Field(default=None, ge=0)
    dye_type: str | None = None
    business_person_name: str | None = None
    source_order_no: str | None = None
    contract_no: str | None = None
    product_no: str | None = None
    inbound_at: datetime | None = None
    outbound_at: datetime | None = None
    remark: str | None = None


class BeamUpdate(BaseModel):
    beam_type: str | None = None
    specification: str | None = None
    capacity: Decimal | None = Field(default=None, ge=0)
    width: Decimal | None = Field(default=None, ge=0)
    workshop_id: int | None = None
    location_code: str | None = None
    status: str | None = None
    is_universal: bool | None = None
    compatible_machine_types: list[str] | None = None
    beam_no: str | None = None
    dye_lot_no: str | None = None
    total_warp_ends: int | None = Field(default=None, ge=0)
    dye_type: str | None = None
    business_person_name: str | None = None
    source_order_no: str | None = None
    contract_no: str | None = None
    product_no: str | None = None
    inbound_at: datetime | None = None
    outbound_at: datetime | None = None
    remark: str | None = None


class CombCreate(BaseModel):
    comb_code: str = Field(..., min_length=1)
    comb_no: str | None = None
    specification: str = Field(..., min_length=1)
    width: Decimal | None = Field(default=None, ge=0)
    workshop_id: int | None = None
    location_code: str | None = None
    status: str = "AVAILABLE"


class CombUpdate(BaseModel):
    comb_no: str | None = None
    specification: str | None = None
    width: Decimal | None = Field(default=None, ge=0)
    workshop_id: int | None = None
    location_code: str | None = None
    status: str | None = None
