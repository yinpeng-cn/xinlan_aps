from datetime import datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB as PG_JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import MappedBase

# ==================== 原始数据层 (fact_) ====================


class FactProductionRawModel(MappedBase):
    """生产数据原始表"""

    __tablename__ = "fact_production_raw"
    __table_args__ = (
        Index("idx_production_line_time", "production_line_id", "collect_time"),
        Index("idx_batch_no", "batch_no"),
        Index("idx_spec", "spec_height", "spec_weight"),
        {"comment": "生产数据原始表"},
    )

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True, comment="自增主键"
    )
    data_source: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="数据来源: PLC/MES"
    )
    production_line_id: Mapped[str] = mapped_column(
        String(32), nullable=False, comment="产线ID"
    )
    batch_no: Mapped[str | None] = mapped_column(
        String(64), nullable=True, comment="生产批次号"
    )
    collect_time: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="采集时间"
    )
    spec_height: Mapped[float | None] = mapped_column(
        Numeric(10, 2), nullable=True, comment="毛高规格(mm)"
    )
    spec_weight: Mapped[float | None] = mapped_column(
        Numeric(10, 2), nullable=True, comment="克重规格(g/m2)"
    )
    total_output_weight: Mapped[float | None] = mapped_column(
        Numeric(18, 6), nullable=True, comment="总产量重量(kg)"
    )
    total_output_length: Mapped[float | None] = mapped_column(
        Numeric(18, 6), nullable=True, comment="总产量长度(m)"
    )
    total_energy: Mapped[float | None] = mapped_column(
        Numeric(18, 6), nullable=True, comment="总能耗(kWh)"
    )
    total_time: Mapped[float | None] = mapped_column(
        Numeric(18, 6), nullable=True, comment="总生产时间(分钟)"
    )
    quality_result: Mapped[str | None] = mapped_column(
        String(16), nullable=True, comment="质检结果: 合格/不合格"
    )
    quality_time: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, comment="质检时间"
    )
    create_time: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, nullable=False, comment="创建时间"
    )
    update_time: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, onupdate=datetime.now, nullable=False, comment="更新时间"
    )


class FactDeviceParamsModel(MappedBase):
    """设备参数原始表"""

    __tablename__ = "fact_device_params"
    __table_args__ = (
        Index("idx_device_line_time", "production_line_id", "device_id", "collect_time"),
        {"comment": "设备参数原始表"},
    )

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True, comment="自增主键"
    )
    production_line_id: Mapped[str] = mapped_column(
        String(32), nullable=False, comment="产线ID"
    )
    device_id: Mapped[str] = mapped_column(
        String(32), nullable=False, comment="设备编号"
    )
    device_type: Mapped[str] = mapped_column(
        String(32), nullable=False, comment="设备类型: 烫光机/刷毛机/剪毛机"
    )
    collect_time: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="采集时间"
    )
    temperature: Mapped[float | None] = mapped_column(
        Numeric(10, 2), nullable=True, comment="温度(℃)"
    )
    speed: Mapped[float | None] = mapped_column(
        Numeric(10, 2), nullable=True, comment="速度(m/min)"
    )
    rotation_speed: Mapped[float | None] = mapped_column(
        Numeric(10, 2), nullable=True, comment="转速(rpm)"
    )
    brush_count: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="刷烫次数"
    )
    running_status: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="运行状态: 运行中/待机/故障"
    )
    height_param: Mapped[float | None] = mapped_column(
        Numeric(10, 2), nullable=True, comment="毛高参数(mm)"
    )
    create_time: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, nullable=False, comment="创建时间"
    )


# ==================== 维度表 (dim_) ====================


class DimProductionLineModel(MappedBase):
    """产线维度表"""

    __tablename__ = "dim_production_line"
    __table_args__ = (
        Index("idx_line_id", "line_id", unique=True),
        {"comment": "产线维度表"},
    )

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True, comment="自增主键"
    )
    line_id: Mapped[str] = mapped_column(
        String(32), nullable=False, unique=True, comment="产线ID"
    )
    line_name: Mapped[str] = mapped_column(
        String(128), nullable=False, comment="产线名称"
    )
    workshop: Mapped[str | None] = mapped_column(
        String(64), nullable=True, comment="所属车间"
    )
    line_type: Mapped[str | None] = mapped_column(
        String(32), nullable=True, comment="产线类型: 前整理/后整理"
    )
    device_count: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="设备数量"
    )
    line_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="正常", comment="产线状态: 正常/停用/维护"
    )
    create_time: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, nullable=False, comment="创建时间"
    )
    update_time: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, onupdate=datetime.now, nullable=False, comment="更新时间"
    )


class DimProcessProfileModel(MappedBase):
    """工艺编号主表"""

    __tablename__ = "dim_process_profile"
    __table_args__ = (
        Index("idx_process_code", "process_code", unique=True),
        Index("idx_spec_height", "spec_height"),
        Index("idx_standard", "is_standard", "spec_height"),
        {"comment": "工艺编号主表"},
    )

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True, comment="自增主键"
    )
    process_code: Mapped[str] = mapped_column(
        String(32), nullable=False, unique=True, comment="工艺编号(唯一)"
    )
    process_name: Mapped[str | None] = mapped_column(
        String(128), nullable=True, comment="工艺名称"
    )
    spec_height: Mapped[float] = mapped_column(
        Numeric(10, 2), nullable=False, comment="适用毛高规格(mm)"
    )
    spec_weight_min: Mapped[float | None] = mapped_column(
        Numeric(10, 2), nullable=True, comment="适用克重下限"
    )
    spec_weight_max: Mapped[float | None] = mapped_column(
        Numeric(10, 2), nullable=True, comment="适用克重上限"
    )
    ironing_temp: Mapped[float | None] = mapped_column(
        Numeric(10, 2), nullable=True, comment="烫光机温度(℃)"
    )
    ironing_speed: Mapped[float | None] = mapped_column(
        Numeric(10, 2), nullable=True, comment="烫光机速度(m/min)"
    )
    brushing_temp: Mapped[float | None] = mapped_column(
        Numeric(10, 2), nullable=True, comment="刷毛机温度(℃)"
    )
    brushing_speed: Mapped[float | None] = mapped_column(
        Numeric(10, 2), nullable=True, comment="刷毛机速度(m/min)"
    )
    brush_count: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="刷烫次数"
    )
    params_json: Mapped[str | None] = mapped_column(
        String(64), nullable=True, comment="其他工艺参数(JSON字符串)"
    )
    source_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default="人工创建", comment="来源类型: 聚类生成/人工创建"
    )
    is_standard: Mapped[bool | None] = mapped_column(
        Boolean, nullable=True, default=False, comment="是否为标准工艺"
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="启用", comment="状态: 启用/禁用/废弃"
    )
    create_time: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, nullable=False, comment="创建时间"
    )
    updated_time: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, onupdate=datetime.now, nullable=False, comment="更新时间"
    )


# ==================== 业务数据表 (biz_) ====================


class BizBatchEfficiencyModel(MappedBase):
    """批次能效记录表"""

    __tablename__ = "biz_batch_efficiency"
    __table_args__ = (
        Index("idx_batch_efficiency_spec", "spec_height", "quality_result"),
        Index("idx_batch_efficiency_process", "process_code"),
        {"comment": "批次能效记录表"},
    )

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True, comment="自增主键"
    )
    batch_no: Mapped[str] = mapped_column(
        String(64), nullable=False, comment="生产批次号"
    )
    production_line_id: Mapped[str] = mapped_column(
        String(32), nullable=False, comment="产线ID"
    )
    process_code: Mapped[str | None] = mapped_column(
        String(32), nullable=True, comment="工艺编号"
    )
    spec_height: Mapped[float] = mapped_column(
        Numeric(10, 2), nullable=False, comment="毛高规格(mm)"
    )
    spec_weight: Mapped[float | None] = mapped_column(
        Numeric(10, 2), nullable=True, comment="克重规格"
    )
    total_output_weight: Mapped[float] = mapped_column(
        Numeric(18, 6), nullable=False, comment="总产量重量(kg)"
    )
    total_output_length: Mapped[float | None] = mapped_column(
        Numeric(18, 6), nullable=True, comment="总产量长度(m)"
    )
    total_energy: Mapped[float] = mapped_column(
        Numeric(18, 6), nullable=False, comment="总能耗(kWh)"
    )
    total_time: Mapped[float] = mapped_column(
        Numeric(18, 6), nullable=False, comment="总生产时间(分钟)"
    )
    unit_energy_weight: Mapped[float] = mapped_column(
        Numeric(18, 6), nullable=False, comment="单位能耗-按重量(kWh/kg)"
    )
    unit_energy_length: Mapped[float | None] = mapped_column(
        Numeric(18, 6), nullable=True, comment="单位能耗-按长度(kWh/m)"
    )
    production_efficiency: Mapped[float] = mapped_column(
        Numeric(18, 6), nullable=False, comment="生产效率(kg/h)"
    )
    energy_score: Mapped[float | None] = mapped_column(
        Numeric(10, 4), nullable=True, comment="能耗得分(0-100)"
    )
    efficiency_score: Mapped[float | None] = mapped_column(
        Numeric(10, 4), nullable=True, comment="效率得分(0-100)"
    )
    total_score: Mapped[float | None] = mapped_column(
        Numeric(10, 4), nullable=True, comment="综合得分"
    )
    quality_result: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="质检结果"
    )
    production_start: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="生产开始时间"
    )
    production_end: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="生产结束时间"
    )
    create_time: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, nullable=False, comment="创建时间"
    )


class BizProcessRecommendationModel(MappedBase):
    """工艺推荐记录表"""

    __tablename__ = "biz_process_recommendation"
    __table_args__ = (
        Index("idx_recommend_spec", "spec_height"),
        {"comment": "工艺推荐记录表"},
    )

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True, comment="自增主键"
    )
    spec_height: Mapped[float] = mapped_column(
        Numeric(10, 2), nullable=False, comment="查询的毛高规格"
    )
    spec_weight: Mapped[float | None] = mapped_column(
        Numeric(10, 2), nullable=True, comment="查询的克重规格"
    )
    recommend_rank: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="推荐排名(1-3)"
    )
    process_code: Mapped[str] = mapped_column(
        String(32), nullable=False, comment="推荐工艺编号"
    )
    avg_unit_energy: Mapped[float] = mapped_column(
        Numeric(18, 6), nullable=False, comment="平均单位能耗"
    )
    avg_efficiency: Mapped[float] = mapped_column(
        Numeric(18, 6), nullable=False, comment="平均生产效率"
    )
    qualified_batches: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="合格批次数"
    )
    total_score: Mapped[float] = mapped_column(
        Numeric(10, 4), nullable=False, comment="综合得分"
    )
    recommend_time: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="推荐生成时间"
    )
    valid_until: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="有效期至"
    )
    create_time: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, nullable=False, comment="创建时间"
    )


class BizProcessEvolutionModel(MappedBase):
    """工艺进化记录表"""

    __tablename__ = "biz_process_evolution"
    __table_args__ = (
        Index("idx_evolution_spec", "spec_height"),
        {"comment": "工艺进化记录表"},
    )

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True, comment="自增主键"
    )
    spec_height: Mapped[float] = mapped_column(
        Numeric(10, 2), nullable=False, comment="毛高规格"
    )
    old_process_code: Mapped[str | None] = mapped_column(
        String(32), nullable=True, comment="原标准工艺编号"
    )
    new_process_code: Mapped[str] = mapped_column(
        String(32), nullable=False, comment="新标准工艺编号"
    )
    trigger_batch_no: Mapped[str] = mapped_column(
        String(64), nullable=False, comment="触发批次号"
    )
    old_unit_energy: Mapped[float | None] = mapped_column(
        Numeric(18, 6), nullable=True, comment="原单位能耗"
    )
    new_unit_energy: Mapped[float] = mapped_column(
        Numeric(18, 6), nullable=False, comment="新单位能耗"
    )
    improvement_rate: Mapped[float | None] = mapped_column(
        Numeric(10, 4), nullable=True, comment="能效提升比例(%)"
    )
    evolution_type: Mapped[str] = mapped_column(
        String(32), nullable=False, comment="进化类型: 新增/优化/替换"
    )
    evolution_time: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="进化时间"
    )
    operator: Mapped[str | None] = mapped_column(
        String(64), nullable=True, comment="操作人(自动/人工)"
    )
    remark: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="备注"
    )
    create_time: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, nullable=False, comment="创建时间"
    )


class BizRealtimeProcessModel(MappedBase):
    """实时工艺识别表"""

    __tablename__ = "biz_realtime_process"
    __table_args__ = (
        Index("idx_realtime_line", "production_line_id"),
        {"comment": "实时工艺识别表"},
    )

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True, comment="自增主键"
    )
    production_line_id: Mapped[str] = mapped_column(
        String(32), nullable=False, comment="产线ID"
    )
    detect_time: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, comment="识别时间"
    )
    matched_process_code: Mapped[str | None] = mapped_column(
        String(32), nullable=True, comment="匹配的工艺编号"
    )
    is_new_process: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, comment="是否新工艺"
    )
    similarity_score: Mapped[float | None] = mapped_column(
        Numeric(10, 4), nullable=True, comment="相似度得分"
    )
    current_params_json: Mapped[str] = mapped_column(
        Text, nullable=False, comment="当前参数快照(JSON字符串)"
    )
    create_time: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, nullable=False, comment="创建时间"
    )


# ==================== 聚合统计表 (agg_) ====================


class AggProcessStatsModel(MappedBase):
    """工艺统计聚合表"""

    __tablename__ = "agg_process_stats"
    __table_args__ = (
        Index("idx_stats_month_spec", "stat_month", "spec_height", "process_code"),
        {"comment": "工艺统计聚合表"},
    )

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True, comment="自增主键"
    )
    stat_month: Mapped[datetime] = mapped_column(
        Date, nullable=False, comment="统计月份"
    )
    spec_height: Mapped[float] = mapped_column(
        Numeric(10, 2), nullable=False, comment="毛高规格"
    )
    process_code: Mapped[str] = mapped_column(
        String(32), nullable=False, comment="工艺编号"
    )
    total_batches: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="总批次数"
    )
    qualified_batches: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="合格批次数"
    )
    qualified_rate: Mapped[float] = mapped_column(
        Numeric(10, 4), nullable=False, comment="合格率"
    )
    avg_unit_energy: Mapped[float] = mapped_column(
        Numeric(18, 6), nullable=False, comment="平均单位能耗"
    )
    min_unit_energy: Mapped[float] = mapped_column(
        Numeric(18, 6), nullable=False, comment="最小单位能耗"
    )
    max_unit_energy: Mapped[float] = mapped_column(
        Numeric(18, 6), nullable=False, comment="最大单位能耗"
    )
    avg_efficiency: Mapped[float] = mapped_column(
        Numeric(18, 6), nullable=False, comment="平均生产效率"
    )
    total_output: Mapped[float] = mapped_column(
        Numeric(18, 6), nullable=False, comment="总产量"
    )
    total_energy: Mapped[float] = mapped_column(
        Numeric(18, 6), nullable=False, comment="总能耗"
    )
    create_time: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, nullable=False, comment="创建时间"
    )


# ==================== 配置表 (cfg_) ====================


class CfgSystemParamModel(MappedBase):
    """系统参数配置表"""

    __tablename__ = "cfg_system_param"
    __table_args__ = (
        Index("idx_param_code", "param_code", unique=True),
        {"comment": "系统参数配置表"},
    )

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True, comment="自增主键"
    )
    param_code: Mapped[str] = mapped_column(
        String(64), nullable=False, unique=True, comment="参数代码"
    )
    param_name: Mapped[str] = mapped_column(
        String(128), nullable=False, comment="参数名称"
    )
    param_value: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="参数值"
    )
    param_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="STRING", comment="参数类型: NUMBER/STRING/JSON"
    )
    description: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="参数描述"
    )
    create_time: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, nullable=False, comment="创建时间"
    )
    update_time: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, onupdate=datetime.now, nullable=False, comment="更新时间"
    )
