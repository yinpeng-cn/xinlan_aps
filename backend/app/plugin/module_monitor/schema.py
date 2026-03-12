from pydantic import BaseModel, ConfigDict, Field

from app.core.validator import DateTimeStr


class RealtimeProcessSchema(BaseModel):
    """实时工艺识别结果"""

    model_config = ConfigDict(from_attributes=True)

    id: int = Field(description="记录ID")
    production_line_id: str = Field(description="产线ID")
    detect_time: DateTimeStr = Field(description="识别时间")
    matched_process_code: str | None = Field(default=None, description="匹配的工艺编号")
    is_new_process: bool = Field(description="是否新工艺")
    similarity_score: float | None = Field(default=None, description="相似度得分")
    current_params_json: dict = Field(description="当前参数快照")
    create_time: DateTimeStr | None = Field(default=None, description="创建时间")


class ProductionLineStatusSchema(BaseModel):
    """产线状态"""

    model_config = ConfigDict(from_attributes=True)

    line_id: str = Field(description="产线ID")
    line_name: str = Field(description="产线名称")
    workshop: str | None = Field(default=None, description="所属车间")
    line_type: str | None = Field(default=None, description="产线类型")
    line_status: str = Field(description="产线状态")
    device_count: int | None = Field(default=None, description="设备数量")
    current_process_code: str | None = Field(default=None, description="当前使用工艺编号")


class MonitorOverviewSchema(BaseModel):
    """产线状态概览"""

    total_lines: int = Field(description="产线总数")
    running_lines: int = Field(description="运行中产线数")
    idle_lines: int = Field(description="停用产线数")
    maintenance_lines: int = Field(description="维护中产线数")
    lines: list[ProductionLineStatusSchema] = Field(description="产线列表")
