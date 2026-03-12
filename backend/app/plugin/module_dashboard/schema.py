from pydantic import BaseModel, Field


class EfficiencySummarySchema(BaseModel):
    """能效汇总数据"""

    total_batches: int = Field(description="总批次数")
    qualified_batches: int = Field(description="合格批次数")
    avg_unit_energy: float = Field(description="平均单位能耗(kWh/kg)")
    avg_efficiency: float = Field(description="平均生产效率(kg/h)")
    qualified_rate: float = Field(description="合格率(%)")


class TopProcessSchema(BaseModel):
    """Top工艺条目"""

    rank: int = Field(description="排名")
    process_code: str = Field(description="工艺编号")
    process_name: str | None = Field(default=None, description="工艺名称")
    avg_unit_energy: float = Field(description="平均单位能耗")
    avg_efficiency: float = Field(description="平均生产效率")
    total_score: float = Field(description="综合得分")
    batch_count: int = Field(description="使用批次数")


class TrendItemSchema(BaseModel):
    """趋势数据条目"""

    date: str = Field(description="日期")
    avg_unit_energy: float = Field(description="平均单位能耗")
    avg_efficiency: float = Field(description="平均生产效率")
    batch_count: int = Field(description="批次数")


class EfficiencyDashboardSchema(BaseModel):
    """能效看板数据"""

    summary: EfficiencySummarySchema = Field(description="汇总数据")
    top_processes: list[TopProcessSchema] = Field(description="Top工艺列表")
    trend: list[TrendItemSchema] = Field(description="趋势数据")


class RadarDimensionSchema(BaseModel):
    """雷达图维度"""

    dimension: str = Field(description="维度名称")
    value: float = Field(description="实际值(0-100)")
    benchmark: float = Field(description="行业基准(0-100)")


class RadarDataSchema(BaseModel):
    """雷达图数据"""

    process_code: str = Field(description="工艺编号")
    process_name: str | None = Field(default=None, description="工艺名称")
    dimensions: list[RadarDimensionSchema] = Field(description="各维度数据")
