from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import SuccessResponse
from app.core.dependencies import AuthPermission
from app.core.logger import log
from app.core.router_class import OperationLogRoute

from .schema import (
    MesQualitySyncRequestSchema,
    PlcSyncRequestSchema,
)
from .service import DataCollectService

DataRouter = APIRouter(route_class=OperationLogRoute, tags=["数据采集管理"])


@DataRouter.post(
    "/plc/sync",
    summary="PLC设备数据同步",
    description="接收PLC系统推送的设备运行数据",
)
async def plc_sync_controller(
    data: PlcSyncRequestSchema,
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:data:plc:sync"]))],
) -> JSONResponse:
    """
    PLC设备数据同步接口

    参数:
    - data (PlcSyncRequestSchema): PLC同步请求数据
    - auth (AuthSchema): 认证信息

    返回:
    - JSONResponse: 同步结果
    """
    result = await DataCollectService.plc_sync_service(auth=auth, data=data)
    log.info(f"PLC设备数据同步成功: {data.device_id}")
    return SuccessResponse(data=result, msg="PLC设备数据同步成功")


@DataRouter.post(
    "/mes/quality",
    summary="MES质检数据同步",
    description="接收MES系统推送的质检结果数据",
)
async def mes_quality_sync_controller(
    data: MesQualitySyncRequestSchema,
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:data:mes:sync"]))],
) -> JSONResponse:
    """
    MES质检数据同步接口

    参数:
    - data (MesQualitySyncRequestSchema): MES质检同步请求数据
    - auth (AuthSchema): 认证信息

    返回:
    - JSONResponse: 同步结果
    """
    result = await DataCollectService.mes_quality_sync_service(auth=auth, data=data)
    log.info(f"MES质检数据同步成功: {data.batch_no}")
    return SuccessResponse(data=result, msg="MES质检数据同步成功")
