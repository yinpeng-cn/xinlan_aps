from pydantic import BaseModel, ConfigDict, Field


class RecommendQuerySchema(BaseModel):
    """最优工艺推荐查询参数"""

    spec_height: float = Field(..., description="毛高规格(mm)")
    spec_weight: float | None = Field(default=None, description="克重规格")
    top_n: int = Field(default=3, ge=1, le=10, description="返回数量")


class RecommendParamsSchema(BaseModel):
    """推荐工艺参数"""

    ironing_temp: float | None = Field(default=None, description="烫光机温度(℃)")
    ironing_speed: float | None = Field(default=None, description="烫光机速度(m/min)")
    brushing_temp: float | None = Field(default=None, description="刷毛机温度(℃)")
    brushing_speed: float | None = Field(default=None, description="刷毛机速度(m/min)")
    brush_count: int | None = Field(default=None, description="刷烫次数")


class RecommendMetricsSchema(BaseModel):
    """推荐工艺指标"""

    avg_unit_energy: float = Field(description="平均单位能耗(kWh/kg)")
    avg_efficiency: float = Field(description="平均生产效率(kg/h)")
    qualified_rate: float = Field(description="合格率(%)")
    qualified_batches: int = Field(description="合格批次数")


class RecommendScoresSchema(BaseModel):
    """推荐工艺得分"""

    energy_score: float = Field(description="能耗得分(0-100)")
    efficiency_score: float = Field(description="效率得分(0-100)")
    total_score: float = Field(description="综合得分")


class RecommendItemSchema(BaseModel):
    """单项推荐结果"""

    model_config = ConfigDict(from_attributes=True)

    rank: int = Field(description="推荐排名")
    process_code: str = Field(description="工艺编号")
    process_name: str | None = Field(default=None, description="工艺名称")
    params: RecommendParamsSchema = Field(description="工艺参数")
    metrics: RecommendMetricsSchema = Field(description="能效指标")
    scores: RecommendScoresSchema = Field(description="评分")


class RecommendResponseSchema(BaseModel):
    """推荐结果响应"""

    spec_height: float = Field(description="查询毛高规格")
    spec_weight: float | None = Field(default=None, description="查询克重规格")
    recommendations: list[RecommendItemSchema] = Field(description="推荐列表")


class CompareRequestSchema(BaseModel):
    """工艺对比请求"""

    process_codes: list[str] = Field(..., min_length=2, max_length=5, description="工艺编号列表")
    spec_height: float | None = Field(default=None, description="毛高规格筛选")


class CompareItemSchema(BaseModel):
    """对比项"""

    model_config = ConfigDict(from_attributes=True)

    process_code: str = Field(description="工艺编号")
    process_name: str | None = Field(default=None, description="工艺名称")
    params: RecommendParamsSchema = Field(description="工艺参数")
    metrics: RecommendMetricsSchema | None = Field(default=None, description="能效指标")
    scores: RecommendScoresSchema | None = Field(default=None, description="评分")
    is_optimal: bool = Field(default=False, description="是否最优工艺")


class CompareResponseSchema(BaseModel):
    """对比结果响应"""

    compare_items: list[CompareItemSchema] = Field(description="对比结果列表")
    optimal_process_code: str | None = Field(default=None, description="最优工艺编号")
