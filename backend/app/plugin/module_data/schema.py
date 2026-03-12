
from pydantic import BaseModel, ConfigDict, Field

# ==================== PLC数据同步 ====================


class PlcDeviceParamsSchema(BaseModel):
    """PLC设备工艺参数"""

    temperature: float | None = Field(default=None, description="温度(℃)")
    speed: float | None = Field(default=None, description="速度(m/min)")
    rotation_speed: float | None = Field(default=None, description="转速(rpm)")
    brush_count: int | None = Field(default=None, description="刷烫次数")


class PlcSyncRequestSchema(BaseModel):
    """PLC设备数据同步请求"""

    device_id: str = Field(..., max_length=32, description="设备编号")
    production_line_id: str = Field(..., max_length=32, description="产线ID")
    collect_time: str = Field(..., description="采集时间 YYYY-MM-DD HH:MM:SS")
    device_type: str = Field(..., max_length=32, description="设备类型")
    running_status: str = Field(..., max_length=16, description="运行状态")
    height_param: float | None = Field(default=None, description="毛高参数(mm)")
    params: PlcDeviceParamsSchema | None = Field(default=None, description="工艺参数")


class PlcSyncResponseSchema(BaseModel):
    """PLC设备数据同步响应"""

    model_config = ConfigDict(from_attributes=True)

    sync_id: int = Field(description="同步记录ID")
    sync_time: str = Field(description="同步时间")


# ==================== MES质检数据同步 ====================


class MesSpecSchema(BaseModel):
    """MES白坯布规格"""

    height: float = Field(..., description="毛高(mm)")
    weight: float = Field(..., description="克重(g/m2)")


class MesQualitySyncRequestSchema(BaseModel):
    """MES质检数据同步请求"""

    batch_no: str = Field(..., max_length=64, description="生产批次号")
    production_line_id: str = Field(..., max_length=32, description="产线ID")
    process_code: str | None = Field(default=None, max_length=32, description="工艺编号")
    spec: MesSpecSchema = Field(..., description="白坯布规格")
    quality_result: str = Field(..., max_length=16, description="质检结果: 合格/不合格")
    quality_time: str = Field(..., description="质检时间")


class MesQualitySyncResponseSchema(BaseModel):
    """MES质检数据同步响应"""

    model_config = ConfigDict(from_attributes=True)

    sync_id: int = Field(description="同步记录ID")
    sync_time: str = Field(description="同步时间")
