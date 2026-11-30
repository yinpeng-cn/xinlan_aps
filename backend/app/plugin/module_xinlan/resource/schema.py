from datetime import date, datetime
from decimal import Decimal

from fastapi import Query
from pydantic import BaseModel, Field, AwareDatetime, field_validator
from typing import Literal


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
        definitions_only: bool = Query(default=False, description="仅返回人工维护的日历定义，不含展开到设备的派生行"),
    ) -> None:
        self.resource_code = resource_code
        self.start_at = start_at
        self.end_at = end_at
        self.calendar_type = calendar_type
        self.definitions_only = definitions_only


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


class CalendarDefinitionSave(BaseModel):
    """资源日历按「一个资源一条定义」保存：生效日之后的日历行整体重写后再展开到设备。"""

    resource_type: str = Field(default="WORKSHOP", min_length=1)
    resource_code: str = Field(..., min_length=1, max_length=64)
    calendar_type: str = Field(default="WORK")
    shift_template_id: int | None = None
    shift_name: str | None = None
    inherit_parent: bool = True
    weekdays: list[int] = Field(default_factory=list)
    effective_from: date
    effective_to: date | None = None
    reason: str | None = None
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


class ShiftTemplateLoomTypeQuantity(BaseModel):
    loom_type: str = Field(..., min_length=1, max_length=64)
    quantity: int = Field(..., ge=1)


class ShiftTemplateShift(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    start: str = Field(..., pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    end: str = Field(..., pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    breakMinutes: int = Field(default=0, ge=0, le=1439)


ShiftTemplateScope = Literal[
    "WS-DY-01", "WS-DY-02", "WS-DY-03", "WS-DY-04", "WEAVING", "ALL"
]


class ShiftTemplateCreate(BaseModel):
    template_code: str = Field(..., min_length=1, max_length=64)
    template_name: str = Field(..., min_length=1, max_length=128)
    shifts: list[ShiftTemplateShift] = Field(..., min_length=1)
    scope_code: ShiftTemplateScope
    dye_machine_codes: list[str] = Field(default_factory=list)
    dye_workshop_codes: list[str] = Field(default_factory=list)
    loom_type_quantities: list[ShiftTemplateLoomTypeQuantity] = Field(default_factory=list)
    active: bool = True


class ShiftTemplateUpdate(BaseModel):
    template_code: str | None = Field(default=None, min_length=1, max_length=64)
    template_name: str | None = Field(default=None, min_length=1, max_length=128)
    shifts: list[ShiftTemplateShift] | None = Field(default=None, min_length=1)
    scope_code: ShiftTemplateScope | None = None
    dye_machine_codes: list[str] | None = None
    dye_workshop_codes: list[str] | None = None
    loom_type_quantities: list[ShiftTemplateLoomTypeQuantity] | None = None
    active: bool | None = None


class BeamCreate(BaseModel):
    beam_code: str = Field(..., min_length=1, max_length=64)
    beam_type: str = Field(..., min_length=1, max_length=32)
    asset_code: str | None = Field(default=None, max_length=64)
    current_workshop_id: int | None = None
    specification: str | None = None
    capacity: Decimal | None = Field(default=None, ge=0)
    capacity_unit: str = "M"
    width: Decimal | None = Field(default=None, ge=0)
    workshop_id: int | None = None
    location_code: str | None = Field(default=None, max_length=64)
    status: str = "UNKNOWN"
    is_universal: bool = True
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
    remark: str | None = Field(default=None, max_length=200)

    @field_validator('beam_code', 'beam_type')
    @classmethod
    def required_beam_text(cls, value):
        if not value.strip():
            raise ValueError('织轴编号和轴型不能为空')
        return value.strip()


class BeamUpdate(BaseModel):
    asset_code: str | None = Field(default=None, max_length=64)
    current_workshop_id: int | None = None
    beam_type: str | None = Field(default=None, min_length=1, max_length=32)
    specification: str | None = None
    capacity: Decimal | None = Field(default=None, ge=0)
    width: Decimal | None = Field(default=None, ge=0)
    workshop_id: int | None = None
    location_code: str | None = Field(default=None, max_length=64)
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


class BeamHistoryImportRow(BaseModel):
    product_category: str = Field(min_length=1, max_length=128)
    product_code: str | None = Field(default=None, max_length=64)
    product_name: str = ""
    yarn_spec: str = Field(min_length=1, max_length=128)
    dye_meters: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    empty_beam_qty: int = Field(gt=0, strict=True)
    source_system: str = Field(min_length=1, max_length=64)
    source_record_id: str = Field(min_length=1, max_length=128)
    batch_no: str = Field(min_length=1, max_length=128)
    is_valid: bool = True
    revision: int = Field(default=1, ge=1)
    import_batch_id: str = Field(min_length=1, max_length=128)

    @field_validator("product_category", "yarn_spec", "source_system", "source_record_id", "batch_no", "import_batch_id")
    @classmethod
    def nonblank(cls, v):
        if not v.strip():
            raise ValueError("字段不得为空白")
        return v.strip()

class BeamHistoryImport(BaseModel):
    rows: list[BeamHistoryImportRow] = Field(min_length=1, max_length=1000)

class BeamLifecycleEvent(BaseModel):
    event_type: Literal["DYE_STARTED", "DYE_COMPLETED", "MOUNT_STARTED", "WEAVE_STARTED",
                        "OFF_MACHINE", "RETURNED", "TURNOVER_COMPLETED", "EXPECTED_RETURN_UPDATED", "EXPECTED_OFF_UPDATED", "EMPTY_VERIFIED"]
    source_system: str = Field(min_length=1, max_length=64)
    source_event_id: str = Field(min_length=1, max_length=128)
    cycle_id: str = Field(min_length=1, max_length=128)
    occurred_at: AwareDatetime
    outsourced: bool = False
    batch_id: int | None = None
    machine_id: int | None = None
    expected_off_machine_at: AwareDatetime | None = None
    expected_return_at: AwareDatetime | None = None

    @field_validator("source_system", "source_event_id", "cycle_id")
    @classmethod
    def nonblank(cls, v):
        if not v.strip():
            raise ValueError("字段不得为空白")
        return v.strip()
