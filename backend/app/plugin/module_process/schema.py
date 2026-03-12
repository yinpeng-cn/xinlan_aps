
from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field

from app.core.validator import DateTimeStr

# ==================== 工艺创建/更新 ====================


class ProcessCreateSchema(BaseModel):
    """工艺创建模型"""

    process_name: str | None = Field(default=None, max_length=128, description="工艺名称")
    spec_height: float = Field(..., description="适用毛高规格(mm)")
    spec_weight_min: float | None = Field(default=None, description="适用克重下限")
    spec_weight_max: float | None = Field(default=None, description="适用克重上限")
    ironing_temp: float | None = Field(default=None, description="烫光机温度(℃)")
    ironing_speed: float | None = Field(default=None, description="烫光机速度(m/min)")
    brushing_temp: float | None = Field(default=None, description="刷毛机温度(℃)")
    brushing_speed: float | None = Field(default=None, description="刷毛机速度(m/min)")
    brush_count: int | None = Field(default=None, description="刷烫次数")
    params_json: str | None = Field(default=None, description="其他工艺参数(JSON字符串)")
    source_type: str = Field(default="人工创建", max_length=16, description="来源类型: 聚类生成/人工创建")
    is_standard: bool | None = Field(default=False, description="是否为标准工艺")
    status: str = Field(default="启用", max_length=16, description="状态: 启用/禁用/废弃")


class ProcessUpdateSchema(BaseModel):
    """工艺更新模型"""

    process_name: str | None = Field(default=None, max_length=128, description="工艺名称")
    spec_height: float | None = Field(default=None, description="适用毛高规格(mm)")
    spec_weight_min: float | None = Field(default=None, description="适用克重下限")
    spec_weight_max: float | None = Field(default=None, description="适用克重上限")
    ironing_temp: float | None = Field(default=None, description="烫光机温度(℃)")
    ironing_speed: float | None = Field(default=None, description="烫光机速度(m/min)")
    brushing_temp: float | None = Field(default=None, description="刷毛机温度(℃)")
    brushing_speed: float | None = Field(default=None, description="刷毛机速度(m/min)")
    brush_count: int | None = Field(default=None, description="刷烫次数")
    params_json: str | None = Field(default=None, description="其他工艺参数(JSON字符串)")
    is_standard: bool | None = Field(default=None, description="是否为标准工艺")
    status: str | None = Field(default=None, max_length=16, description="状态: 启用/禁用/废弃")


class ProcessOutSchema(BaseModel):
    """工艺输出模型"""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(description="主键ID")
    process_code: str = Field(description="工艺编号")
    process_name: str | None = Field(default=None, description="工艺名称")
    spec_height: float = Field(description="适用毛高规格(mm)")
    spec_weight_min: float | None = Field(default=None, description="适用克重下限")
    spec_weight_max: float | None = Field(default=None, description="适用克重上限")
    ironing_temp: float | None = Field(default=None, description="烫光机温度(℃)")
    ironing_speed: float | None = Field(default=None, description="烫光机速度(m/min)")
    brushing_temp: float | None = Field(default=None, description="刷毛机温度(℃)")
    brushing_speed: float | None = Field(default=None, description="刷毛机速度(m/min)")
    brush_count: int | None = Field(default=None, description="刷烫次数")
    params_json: str | None = Field(default=None, description="其他工艺参数(JSON字符串)")
    source_type: str = Field(description="来源类型")
    is_standard: bool | None = Field(default=None, description="是否为标准工艺")
    status: str = Field(description="状态")
    create_time: DateTimeStr | None = Field(default=None, description="创建时间")
    update_time: DateTimeStr | None = Field(default=None, description="更新时间")


class ProcessStatusUpdateSchema(BaseModel):
    """工艺状态变更模型"""

    status: str = Field(..., max_length=16, description="状态: 启用/禁用/废弃")


# ==================== 查询参数 ====================


class ProcessQueryParam:
    """工艺列表查询参数"""

    def __init__(
        self,
        spec_height: float | None = Query(default=None, description="毛高规格筛选"),
        status: str | None = Query(default=None, description="状态筛选"),
        is_standard: bool | None = Query(default=None, description="是否标准工艺"),
        process_code: str | None = Query(default=None, description="工艺编号", max_length=32),
        process_name: str | None = Query(default=None, description="工艺名称", max_length=128),
    ) -> None:
        self.spec_height = spec_height
        self.status = status
        self.is_standard = is_standard
        self.process_code = process_code
        self.process_name = (
            ("like", f"%{process_name.strip()}%") if process_name and process_name.strip() else None
        )
