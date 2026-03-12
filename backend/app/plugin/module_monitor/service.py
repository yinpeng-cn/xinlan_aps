from app.api.v1.module_system.auth.schema import AuthSchema
from app.core.exceptions import CustomException
from app.core.logger import log

from .crud import ProductionLineCRUD, RealtimeProcessCRUD
from .schema import (
    MonitorOverviewSchema,
    ProductionLineStatusSchema,
    RealtimeProcessSchema,
)


class MonitorService:
    """实时监控服务层"""

    @classmethod
    async def get_realtime_process_service(
        cls, auth: AuthSchema, production_line_id: str
    ) -> dict:
        """
        获取产线实时工艺识别结果

        参数:
        - auth (AuthSchema): 认证信息
        - production_line_id (str): 产线ID

        返回:
        - dict: 实时工艺识别结果
        """
        # 验证产线是否存在
        line = await ProductionLineCRUD(auth).get_by_line_id(line_id=production_line_id)
        if not line:
            raise CustomException(msg=f"产线 {production_line_id} 不存在")

        # 获取最新的工艺识别记录
        record = await RealtimeProcessCRUD(auth).get_latest_by_line(
            production_line_id=production_line_id
        )

        if not record:
            return {
                "production_line_id": production_line_id,
                "line_name": line.line_name,
                "message": "暂无工艺识别记录",
                "record": None,
            }

        record_dict = RealtimeProcessSchema.model_validate(record).model_dump()
        log.info(f"获取产线实时工艺识别成功: {production_line_id}")

        return {
            "production_line_id": production_line_id,
            "line_name": line.line_name,
            "record": record_dict,
        }

    @classmethod
    async def get_overview_service(cls, auth: AuthSchema) -> dict:
        """
        获取产线状态概览

        参数:
        - auth (AuthSchema): 认证信息

        返回:
        - dict: 产线状态概览
        """
        lines = await ProductionLineCRUD(auth).get_all_lines()

        running_count = 0
        idle_count = 0
        maintenance_count = 0
        line_status_list = []

        for line in lines:
            if line.line_status == "正常":
                running_count += 1
            elif line.line_status == "停用":
                idle_count += 1
            elif line.line_status == "维护":
                maintenance_count += 1

            # 获取最新工艺识别记录
            latest_record = await RealtimeProcessCRUD(auth).get_latest_by_line(
                production_line_id=line.line_id
            )
            current_process = latest_record.matched_process_code if latest_record else None

            line_status_list.append(ProductionLineStatusSchema(
                line_id=line.line_id,
                line_name=line.line_name,
                workshop=line.workshop,
                line_type=line.line_type,
                line_status=line.line_status,
                device_count=line.device_count,
                current_process_code=current_process,
            ))

        result = MonitorOverviewSchema(
            total_lines=len(lines),
            running_lines=running_count,
            idle_lines=idle_count,
            maintenance_lines=maintenance_count,
            lines=line_status_list,
        )
        log.info("获取产线状态概览成功")
        return result.model_dump()
