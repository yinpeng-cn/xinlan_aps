from collections.abc import Sequence

from app.api.v1.module_system.auth.schema import AuthSchema
from app.core.base_crud import CRUDBase
from app.plugin.module_process.model import (
    AggProcessStatsModel,
    BizBatchEfficiencyModel,
)


class StatsBatchCRUD(CRUDBase[BizBatchEfficiencyModel, dict, dict]):
    """统计用批次能效数据层"""

    def __init__(self, auth: AuthSchema) -> None:
        self.auth = auth
        super().__init__(model=BizBatchEfficiencyModel, auth=auth)

    async def get_by_date_range(
        self,
        start_date: str,
        end_date: str,
        spec_height: float | None = None,
    ) -> Sequence[BizBatchEfficiencyModel]:
        """按日期范围获取批次能效数据"""
        search: dict = {
            "create_time": ("between", (start_date, end_date)),
        }
        if spec_height is not None:
            search["spec_height"] = spec_height
        return await self.list(search=search, order_by=[{"create_time": "asc"}])


class StatsAggCRUD(CRUDBase[AggProcessStatsModel, dict, dict]):
    """聚合统计数据层"""

    def __init__(self, auth: AuthSchema) -> None:
        self.auth = auth
        super().__init__(model=AggProcessStatsModel, auth=auth)

    async def get_by_spec_and_period(
        self,
        spec_height: float,
        start_month: str | None = None,
        end_month: str | None = None,
    ) -> Sequence[AggProcessStatsModel]:
        """按规格和周期获取聚合数据"""
        search: dict = {"spec_height": spec_height}
        if start_month and end_month:
            search["stat_month"] = ("between", (start_month, end_month))
        return await self.list(search=search, order_by=[{"stat_month": "asc"}])
