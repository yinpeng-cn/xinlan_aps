from datetime import datetime

from app.api.v1.module_system.auth.schema import AuthSchema
from app.core.exceptions import CustomException
from app.core.logger import log

from .crud import FactDeviceParamsCRUD, FactProductionRawCRUD
from .schema import (
    MesQualitySyncRequestSchema,
    MesQualitySyncResponseSchema,
    PlcSyncRequestSchema,
    PlcSyncResponseSchema,
)


class DataCollectService:
    """数据采集服务层"""

    @classmethod
    async def plc_sync_service(
        cls, auth: AuthSchema, data: PlcSyncRequestSchema
    ) -> dict:
        """
        PLC设备数据同步

        参数:
        - auth (AuthSchema): 认证信息
        - data (PlcSyncRequestSchema): PLC同步请求数据

        返回:
        - dict: 同步结果
        """
        try:
            collect_time = datetime.strptime(data.collect_time, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            raise CustomException(msg="采集时间格式错误，应为 YYYY-MM-DD HH:MM:SS")

        params_dict = data.params.model_dump() if data.params else {}

        device_data = {
            "production_line_id": data.production_line_id,
            "device_id": data.device_id,
            "device_type": data.device_type,
            "collect_time": collect_time,
            "running_status": data.running_status,
            "height_param": data.height_param,
            "temperature": params_dict.get("temperature"),
            "speed": params_dict.get("speed"),
            "rotation_speed": params_dict.get("rotation_speed"),
            "brush_count": params_dict.get("brush_count"),
            "params_json": params_dict if params_dict else None,
        }

        obj = await FactDeviceParamsCRUD(auth).create_device_params(data=device_data)
        log.info(f"PLC设备数据同步成功: device_id={data.device_id}")

        return PlcSyncResponseSchema(
            sync_id=obj.id,
            sync_time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        ).model_dump()

    @classmethod
    async def mes_quality_sync_service(
        cls, auth: AuthSchema, data: MesQualitySyncRequestSchema
    ) -> dict:
        """
        MES质检数据同步

        参数:
        - auth (AuthSchema): 认证信息
        - data (MesQualitySyncRequestSchema): MES质检同步请求数据

        返回:
        - dict: 同步结果
        """
        try:
            quality_time = datetime.strptime(data.quality_time, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            raise CustomException(msg="质检时间格式错误，应为 YYYY-MM-DD HH:MM:SS")

        production_data = {
            "data_source": "MES",
            "production_line_id": data.production_line_id,
            "batch_no": data.batch_no,
            "collect_time": quality_time,
            "spec_height": data.spec.height,
            "spec_weight": data.spec.weight,
            "quality_result": data.quality_result,
            "quality_time": quality_time,
        }

        obj = await FactProductionRawCRUD(auth).create_production_raw(data=production_data)
        log.info(f"MES质检数据同步成功: batch_no={data.batch_no}")

        return MesQualitySyncResponseSchema(
            sync_id=obj.id,
            sync_time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        ).model_dump()
