from collections.abc import Sequence

from app.api.v1.module_system.auth.schema import AuthSchema
from app.core.base_crud import CRUDBase
from app.plugin.module_process.model import (
    BizRealtimeProcessModel,
    DimProductionLineModel,
)


class RealtimeProcessCRUD(CRUDBase[BizRealtimeProcessModel, dict, dict]):
    """实时工艺识别数据层"""

    def __init__(self, auth: AuthSchema) -> None:
        self.auth = auth
        super().__init__(model=BizRealtimeProcessModel, auth=auth)

    async def get_latest_by_line(
        self, production_line_id: str
    ) -> BizRealtimeProcessModel | None:
        """获取产线最新的工艺识别记录"""
        results = await self.list(
            search={"production_line_id": production_line_id},
            order_by=[{"detect_time": "desc"}],
        )
        return results[0] if results else None

    async def create_realtime_record(self, data: dict) -> BizRealtimeProcessModel:
        """创建实时识别记录"""
        return await self.create(data=data)


class ProductionLineCRUD(CRUDBase[DimProductionLineModel, dict, dict]):
    """产线维度数据层"""

    def __init__(self, auth: AuthSchema) -> None:
        self.auth = auth
        super().__init__(model=DimProductionLineModel, auth=auth)

    async def get_all_lines(self) -> Sequence[DimProductionLineModel]:
        """获取所有产线"""
        return await self.list(order_by=[{"line_id": "asc"}])

    async def get_by_line_id(self, line_id: str) -> DimProductionLineModel | None:
        """根据产线ID查询"""
        return await self.get(line_id=line_id)
