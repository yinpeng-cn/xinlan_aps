from datetime import datetime

from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field


class ProcessRouteOutSchema(BaseModel):
    """工艺路线接口返回的数据格式。"""

    # 允许 Pydantic 直接读取 SQLAlchemy 模型对象
    model_config = ConfigDict(from_attributes=True)

    # 主键 ID
    id: int

    # 租户信息
    tenant_id: str
    tenant_name: str

    # 工艺路线编号和版本
    route_code: str
    route_version: str

    # 对应产品 ID
    product_id: int
    product_code: str | None = None
    product_name: str | None = None
    specification: str | None = None
    specification_source: str | None = None
    specification_status: str | None = None
    specification_orders: list[str] = Field(default_factory=list)

    # 生效时间和失效时间
    effective_from: datetime
    effective_to: datetime | None = None

    # 工艺路线状态
    status: str

    # 来源系统和来源版本
    source_system: str | None = None
    source_version: str | None = None
    schedule_version: str | None = None
    production_batch_nos: list[str] = Field(default_factory=list)

    # 创建和修改时间
    created_time: datetime
    updated_time: datetime

    # 创建人、修改人和数据版本
    created_id: int | None = None
    updated_id: int | None = None
    version: int


class ProcessRouteQueryParam:  # noqa: B903 - FastAPI 使用该类收集查询参数
    """工艺路线列表接口的查询参数。"""

    def __init__(
        self,
        # 按工艺路线编号筛选，例如 MOCK-ROUTE-BLUE
        route_code: str | None = Query(
            default=None,
            description="工艺路线编号",
        ),

        # 按工艺路线版本筛选，例如 V1
        route_version: str | None = Query(
            default=None,
            description="工艺路线版本",
        ),

        # 按状态筛选，例如 ACTIVE
        status: str | None = Query(
            default=None,
            description="工艺路线状态",
        ),
    ) -> None:
        # 保存前端传入的查询条件
        self.route_code = route_code
        self.route_version = route_version
        self.status = status


class ProcessRouteCreateSchema(BaseModel):
    """新增工艺路线时接收的数据格式。"""

    # 工艺路线编号
    route_code: str = Field(
        ...,
        min_length=1,
        description="工艺路线编号",
    )

    # 工艺路线版本
    route_version: str = Field(
        default="V1",
        min_length=1,
        description="工艺路线版本",
    )

    # 对应产品 ID
    product_id: int = Field(
        ...,
        description="产品 ID",
    )

    # 生效时间
    effective_from: datetime = Field(
        ...,
        description="生效时间",
    )

    # 失效时间，可以为空
    effective_to: datetime | None = Field(
        default=None,
        description="失效时间",
    )

    # 新增时默认是草稿状态
    status: str = Field(
        default="DRAFT",
        description="工艺路线状态",
    )

    # 来源系统
    source_system: str | None = Field(
        default="MANUAL",
        description="来源系统",
    )

    # 来源版本
    source_version: str | None = Field(
        default="V1",
        description="来源版本",
    )


class ProcessRouteUpdateSchema(BaseModel):
    """修改工艺路线时接收的数据格式。"""

    # 所有字段都可选，只修改实际传入的字段
    route_code: str | None = Field(
        default=None,
        description="工艺路线编号",
    )

    route_version: str | None = Field(
        default=None,
        description="工艺路线版本",
    )

    product_id: int | None = Field(
        default=None,
        description="产品 ID",
    )

    effective_from: datetime | None = Field(
        default=None,
        description="生效时间",
    )

    effective_to: datetime | None = Field(
        default=None,
        description="失效时间",
    )

    status: str | None = Field(
        default=None,
        description="工艺路线状态",
    )

    source_system: str | None = Field(
        default=None,
        description="来源系统",
    )

    source_version: str | None = Field(
        default=None,
        description="来源版本",
    )


class ProcessOperationOutSchema(BaseModel):
    """工艺路线步骤接口返回的数据格式。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: str
    tenant_name: str
    route_id: int
    operation_id: int

    # 下面三个字段来自工艺字典表，便于前端直接显示步骤名称
    operation_code: str
    operation_name: str
    operation_category: str | None = None

    seq_no: int
    duration_mode: str
    standard_qty: float | None = None
    quantity_unit: str | None = None
    standard_minutes: int
    setup_minutes: int
    changeover_minutes: int
    min_transfer_minutes: int
    resource_type: str
    can_outsource: bool
    outsource_lead_minutes: int | None = None
    min_transfer_qty: float | None = None
    max_batch_qty: float | None = None
    loss_rate: float | None = None
    status: str
    created_time: datetime
    updated_time: datetime
    created_id: int | None = None
    updated_id: int | None = None
    version: int


class ProcessOperationCreateSchema(BaseModel):
    """新增工艺路线步骤时接收的数据格式。"""

    # operation_id 只允许引用当前租户已有的工艺字典记录
    operation_id: int = Field(..., description="工艺字典 ID")
    seq_no: int = Field(..., ge=1, description="步骤顺序，从 1 开始")
    duration_mode: str = Field(default="BY_QUANTITY", min_length=1, description="时长计算方式")
    standard_qty: float | None = Field(default=None, ge=0, description="标准数量")
    quantity_unit: str | None = Field(default=None, description="数量单位")
    standard_minutes: int = Field(..., ge=0, description="标准加工分钟数")
    setup_minutes: int = Field(default=0, ge=0, description="准备分钟数")
    changeover_minutes: int = Field(default=0, ge=0, description="换产分钟数")
    min_transfer_minutes: int = Field(default=0, ge=0, description="最小转移分钟数")
    resource_type: str = Field(default="MACHINE", min_length=1, description="资源类型")
    can_outsource: bool = Field(default=False, description="是否允许外协")
    outsource_lead_minutes: int | None = Field(default=None, ge=0, description="外协提前期分钟数")
    status: str = Field(default="ACTIVE", min_length=1, description="步骤状态")


class ProcessOperationUpdateSchema(BaseModel):
    """修改工艺路线步骤时接收的数据格式。"""

    # 所有字段可选，避免未传字段被默认值覆盖
    operation_id: int | None = Field(default=None, description="工艺字典 ID")
    seq_no: int | None = Field(default=None, ge=1, description="步骤顺序，从 1 开始")
    duration_mode: str | None = Field(default=None, min_length=1, description="时长计算方式")
    standard_qty: float | None = Field(default=None, ge=0, description="标准数量")
    quantity_unit: str | None = Field(default=None, description="数量单位")
    standard_minutes: int | None = Field(default=None, ge=0, description="标准加工分钟数")
    setup_minutes: int | None = Field(default=None, ge=0, description="准备分钟数")
    changeover_minutes: int | None = Field(default=None, ge=0, description="换产分钟数")
    min_transfer_minutes: int | None = Field(default=None, ge=0, description="最小转移分钟数")
    resource_type: str | None = Field(default=None, min_length=1, description="资源类型")
    can_outsource: bool | None = Field(default=None, description="是否允许外协")
    outsource_lead_minutes: int | None = Field(default=None, ge=0, description="外协提前期分钟数")
    status: str | None = Field(default=None, min_length=1, description="步骤状态")


class ProcessPrecedenceOutSchema(BaseModel):
    """工序前后置关系接口返回格式。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: str
    tenant_name: str
    route_id: int
    predecessor_operation_id: int
    predecessor_operation_code: str
    predecessor_operation_name: str
    successor_operation_id: int
    successor_operation_code: str
    successor_operation_name: str
    precedence_type: str = Field(pattern="^(FS|SS|FF|SF)$")
    min_lag_minutes: int
    max_lag_minutes: int | None = None
    created_time: datetime
    updated_time: datetime
    created_id: int | None = None
    updated_id: int | None = None
    version: int


class ProcessPrecedenceCreateSchema(BaseModel):
    """新增工序前后置关系时的请求格式。"""

    predecessor_operation_id: int = Field(..., description="前置工序字典 ID")
    successor_operation_id: int = Field(..., description="后置工序字典 ID")
    precedence_type: str = Field(
        default="FS",
        pattern="^(FS|SS|FF|SF)$",
        description="Dependency type: FS, SS, FF, or SF",
    )
    min_lag_minutes: int = Field(
        default=0,
        ge=0,
        description="前置工序完成后至少等待的分钟数",
    )
    max_lag_minutes: int | None = Field(
        default=None,
        ge=0,
        description="允许的最大等待分钟数，可不填",
    )


class ProcessPrecedenceUpdateSchema(BaseModel):
    """修改工序前后置关系时的请求格式。"""

    predecessor_operation_id: int | None = Field(
        default=None,
        description="前置工序字典 ID",
    )
    successor_operation_id: int | None = Field(
        default=None,
        description="后置工序字典 ID",
    )
    precedence_type: str | None = Field(
        default=None,
        pattern="^(FS|SS|FF|SF)$",
        description="Dependency type: FS, SS, FF, or SF",
    )
    min_lag_minutes: int | None = Field(
        default=None,
        ge=0,
        description="前置工序完成后至少等待的分钟数",
    )
    max_lag_minutes: int | None = Field(
        default=None,
        ge=0,
        description="允许的最大等待分钟数",
    )


class ProductResourceMappingOutSchema(BaseModel):
    """产品与设备能力映射接口返回格式。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: str
    tenant_name: str
    product_id: int
    operation_id: int
    operation_code: str
    operation_name: str
    resource_type: str
    resource_code: str
    machine_id: int | None = None
    machine_name: str | None = None
    machine_status: str | None = None
    workshop_name: str | None = None
    machine_exists: bool = False
    mapping_type: str
    efficiency_factor: float
    min_batch_qty: float | None = None
    max_batch_qty: float | None = None
    source: str | None = None
    effective_from: datetime
    effective_to: datetime | None = None
    status: str
    created_time: datetime
    updated_time: datetime
    created_id: int | None = None
    updated_id: int | None = None
    version: int


class ProductResourceMappingCreateSchema(BaseModel):
    """新增产品设备能力映射时的请求格式。"""

    operation_id: int = Field(..., description="工艺字典 ID")
    resource_type: str = Field(default="MACHINE", min_length=1, description="资源类型")
    resource_code: str = Field(..., min_length=1, description="设备或资源编码")
    mapping_type: str = Field(
        default="ALLOWED",
        min_length=1,
        description="映射类型，例如 PREFERRED、ALLOWED",
    )
    efficiency_factor: float = Field(
        default=1,
        gt=0,
        description="效率系数，必须大于 0",
    )
    min_batch_qty: float | None = Field(default=None, ge=0, description="最小批量")
    max_batch_qty: float | None = Field(default=None, ge=0, description="最大批量")
    source: str | None = Field(default=None, max_length=255, description="数据来源说明")
    effective_from: datetime | None = Field(default=None, description="生效时间")
    effective_to: datetime | None = Field(default=None, description="失效时间")
    status: str = Field(default="ACTIVE", min_length=1, description="映射状态")


class ProductResourceMappingUpdateSchema(BaseModel):
    """修改产品设备能力映射时的请求格式。"""

    operation_id: int | None = Field(default=None, description="工艺字典 ID")
    resource_type: str | None = Field(default=None, min_length=1, description="资源类型")
    resource_code: str | None = Field(default=None, min_length=1, description="设备或资源编码")
    mapping_type: str | None = Field(default=None, min_length=1, description="映射类型")
    efficiency_factor: float | None = Field(default=None, gt=0, description="效率系数")
    min_batch_qty: float | None = Field(default=None, ge=0, description="最小批量")
    max_batch_qty: float | None = Field(default=None, ge=0, description="最大批量")
    source: str | None = Field(default=None, max_length=255, description="数据来源说明")
    effective_from: datetime | None = Field(default=None, description="生效时间")
    effective_to: datetime | None = Field(default=None, description="失效时间")
    status: str | None = Field(default=None, min_length=1, description="映射状态")


class OperationOutSchema(BaseModel):
    """工艺字典接口返回格式。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: str
    tenant_name: str
    operation_code: str
    operation_name: str
    operation_category: str | None = None
    status: str
    description: str | None = None
    created_time: datetime
    updated_time: datetime
    created_id: int | None = None
    updated_id: int | None = None
    version: int


class OperationCreateSchema(BaseModel):
    """新增工艺字典时的请求格式。"""

    operation_code: str = Field(..., min_length=1, description="工序编码")
    operation_name: str = Field(..., min_length=1, description="工序名称")
    operation_category: str | None = Field(default=None, description="工序类别")
    description: str | None = Field(default=None, description="工序说明")
    status: str = Field(default="ACTIVE", min_length=1, description="工序状态")


class OperationUpdateSchema(BaseModel):
    """修改工艺字典时的请求格式。"""

    operation_code: str | None = Field(default=None, min_length=1, description="工序编码")
    operation_name: str | None = Field(default=None, min_length=1, description="工序名称")
    operation_category: str | None = Field(default=None, description="工序类别")
    description: str | None = Field(default=None, description="工序说明")
    status: str | None = Field(default=None, min_length=1, description="工序状态")
