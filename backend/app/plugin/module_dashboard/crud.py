from collections.abc import Sequence

from app.api.v1.module_system.auth.schema import AuthSchema
from app.core.base_crud import CRUDBase
from app.plugin.module_process.model import (
    AggProcessStatsModel,
    BizBatchEfficiencyModel,
)


class DashboardBatchCRUD(CRUDBase[BizBatchEfficiencyModel, dict, dict]):
    """看板批次能效数据层"""

    def __init__(self, auth: AuthSchema) -> None:
        self.auth = auth
        super().__init__(model=BizBatchEfficiencyModel, auth=auth)

    async def get_by_spec(
        self, spec_height: float | None = None
    ) -> Sequence[BizBatchEfficiencyModel]:
        """按规格获取批次能效数据"""
        search = {}
        if spec_height is not None:
            search["spec_height"] = spec_height
        return await self.list(search=search if search else None, order_by=[{"create_time": "desc"}])


class DashboardStatsCRUD(CRUDBase[AggProcessStatsModel, dict, dict]):
    """看板统计数据层"""

    def __init__(self, auth: AuthSchema) -> None:
        self.auth = auth
        super().__init__(model=AggProcessStatsModel, auth=auth)

    async def get_stats_by_spec(
        self, spec_height: float | None = None
    ) -> Sequence[AggProcessStatsModel]:
        """按规格获取统计数据"""
        search = {}
        if spec_height is not None:
            search["spec_height"] = spec_height
        return await self.list(search=search if search else None, order_by=[{"stat_month": "desc"}])
