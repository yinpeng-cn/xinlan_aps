
from app.api.v1.module_system.auth.schema import AuthSchema
from app.core.base_crud import CRUDBase
from app.plugin.module_process.model import FactDeviceParamsModel, FactProductionRawModel


class FactProductionRawCRUD(CRUDBase[FactProductionRawModel, dict, dict]):
    """生产数据原始表数据层"""

    def __init__(self, auth: AuthSchema) -> None:
        self.auth = auth
        super().__init__(model=FactProductionRawModel, auth=auth)

    async def create_production_raw(self, data: dict) -> FactProductionRawModel:
        """创建生产原始数据"""
        return await self.create(data=data)

    async def get_by_batch_no(self, batch_no: str) -> FactProductionRawModel | None:
        """根据批次号查询"""
        return await self.get(batch_no=batch_no)


class FactDeviceParamsCRUD(CRUDBase[FactDeviceParamsModel, dict, dict]):
    """设备参数原始表数据层"""

    def __init__(self, auth: AuthSchema) -> None:
        self.auth = auth
        super().__init__(model=FactDeviceParamsModel, auth=auth)

    async def create_device_params(self, data: dict) -> FactDeviceParamsModel:
        """创建设备参数数据"""
        return await self.create(data=data)
