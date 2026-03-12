from collections.abc import Sequence

from app.api.v1.module_system.auth.schema import AuthSchema
from app.core.base_crud import CRUDBase
from app.plugin.module_process.model import (
    BizBatchEfficiencyModel,
    BizProcessRecommendationModel,
)


class RecommendCRUD(CRUDBase[BizProcessRecommendationModel, dict, dict]):
    """工艺推荐数据层"""

    def __init__(self, auth: AuthSchema) -> None:
        self.auth = auth
        super().__init__(model=BizProcessRecommendationModel, auth=auth)

    async def create_recommendation(self, data: dict) -> BizProcessRecommendationModel:
        """创建推荐记录"""
        return await self.create(data=data)


class BatchEfficiencyCRUD(CRUDBase[BizBatchEfficiencyModel, dict, dict]):
    """批次能效数据层"""

    def __init__(self, auth: AuthSchema) -> None:
        self.auth = auth
        super().__init__(model=BizBatchEfficiencyModel, auth=auth)

    async def get_qualified_by_spec(
        self, spec_height: float, spec_weight: float | None = None
    ) -> Sequence[BizBatchEfficiencyModel]:
        """获取指定规格的合格批次能效数据"""
        search = {
            "spec_height": spec_height,
            "quality_result": "合格",
        }
        if spec_weight is not None:
            search["spec_weight"] = spec_weight
        return await self.list(search=search, order_by=[{"unit_energy_weight": "asc"}])

    async def get_by_process_code(
        self, process_code: str, quality_result: str = "合格"
    ) -> Sequence[BizBatchEfficiencyModel]:
        """获取指定工艺的能效数据"""
        search = {"process_code": process_code, "quality_result": quality_result}
        return await self.list(search=search)
