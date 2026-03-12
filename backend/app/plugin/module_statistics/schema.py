from pydantic import BaseModel, Field


class ProcessUsageItemSchema(BaseModel):
    """工艺使用统计条目"""

    process_code: str = Field(description="工艺编号")
    process_name: str | None = Field(default=None, description="工艺名称")
    total_batches: int = Field(description="总使用批次数")
    qualified_batches: int = Field(description="合格批次数")
    qualified_rate: float = Field(description="合格率(%)")
    avg_unit_energy: float = Field(description="平均单位能耗")
    total_output: float = Field(description="总产量(kg)")


class ProcessUsageResponseSchema(BaseModel):
    """工艺使用统计响应"""

    start_date: str = Field(description="开始日期")
    end_date: str = Field(description="结束日期")
    spec_height: float | None = Field(default=None, description="毛高规格筛选")
    items: list[ProcessUsageItemSchema] = Field(description="使用统计列表")


class EnergyTrendItemSchema(BaseModel):
    """能效趋势条目"""

    period: str = Field(description="统计周期")
    avg_unit_energy: float = Field(description="平均单位能耗(kWh/kg)")
    min_unit_energy: float = Field(description="最低单位能耗")
    max_unit_energy: float = Field(description="最高单位能耗")
    avg_efficiency: float = Field(description="平均生产效率(kg/h)")
    total_batches: int = Field(description="批次数")
    total_output: float = Field(description="总产量(kg)")


class EnergyTrendResponseSchema(BaseModel):
    """能效趋势分析响应"""

    spec_height: float = Field(description="毛高规格")
    granularity: str = Field(description="统计粒度: day/week/month")
    period: int = Field(description="统计周期数")
    items: list[EnergyTrendItemSchema] = Field(description="趋势数据列表")
