from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import ResponseSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .crud import EquipmentFaultCRUD
from .schema import (
    EquipmentDeviceOutSchema,
    EquipmentFaultOutSchema,
    EquipmentFaultQueryParam,
    EquipmentFaultSummarySchema,
    EquipmentFaultSyncOutSchema,
)
from .service import EquipmentFaultService

EquipmentFaultRouter = APIRouter(
    route_class=OperationLogRoute,
    prefix="/equipment/faults",
    tags=["设备状态与停机记录"],
)

_QUERY_PERMISSION = ["module_xinlan:equipment_fault:query"]
_ALL_RECORDS_QUERY = EquipmentFaultQueryParam(None, None, None, None, None, True)


@EquipmentFaultRouter.get("/devices", summary="查询设备台账快照")
async def get_equipment_devices_controller(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(_QUERY_PERMISSION))],
) -> ResponseSchema[list[EquipmentDeviceOutSchema]]:
    rows = await EquipmentFaultCRUD.get_device_rows(db, auth.tenant_id)
    return ResponseSchema(data=rows, msg="设备台账查询成功")


@EquipmentFaultRouter.get("", summary="查询设备状态与停机记录")
async def get_equipment_fault_list_controller(
    query: Annotated[EquipmentFaultQueryParam, Depends()],
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(_QUERY_PERMISSION))],
) -> ResponseSchema[list[EquipmentFaultOutSchema]]:
    """统一查询故障、保养、维修和锁机记录。"""
    rows = await EquipmentFaultService.get_list_service(db, auth.tenant_id, query)
    return ResponseSchema(data=rows, msg="设备状态与停机记录查询成功")


@EquipmentFaultRouter.get("/summary", summary="查询设备停机统计")
async def get_equipment_fault_summary_controller(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(_QUERY_PERMISSION))],
) -> ResponseSchema[EquipmentFaultSummarySchema]:
    """查询顶部统计卡片需要的数据。"""
    rows = await EquipmentFaultService.get_list_service(
        db,
        auth.tenant_id,
        _ALL_RECORDS_QUERY,
    )
    return ResponseSchema(data=EquipmentFaultService.summary(rows), msg="设备停机统计查询成功")


@EquipmentFaultRouter.post("/sync", summary="同步本地设备状态快照")
async def sync_equipment_fault_controller(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(_QUERY_PERMISSION))],
) -> ResponseSchema[EquipmentFaultSyncOutSchema]:
    """
    当前从本地 PostgreSQL 刷新设备快照。

    真实 ERP/MES 对接资料到位后，只替换该接口内部的取数实现，前端无需改动。
    """
    rows = await EquipmentFaultService.get_list_service(
        db,
        auth.tenant_id,
        _ALL_RECORDS_QUERY,
    )
    return ResponseSchema(
        data={"mode": "LOCAL_DATABASE", "summary": EquipmentFaultService.summary(rows), "records": rows},
        msg="设备状态快照同步成功",
    )


@EquipmentFaultRouter.post("/recalculate-impact", summary="重新计算设备停机排产影响")
async def recalculate_equipment_impact_controller(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(_QUERY_PERMISSION))],
) -> ResponseSchema[EquipmentFaultSyncOutSchema]:
    """按当前停机时窗与排程任务重新计算影响数量，不修改业务数据。"""
    rows = await EquipmentFaultService.get_list_service(
        db,
        auth.tenant_id,
        _ALL_RECORDS_QUERY,
    )
    return ResponseSchema(
        data={"mode": "LOCAL_DATABASE", "summary": EquipmentFaultService.summary(rows), "records": rows},
        msg="设备停机排产影响重新计算成功",
    )


@EquipmentFaultRouter.get("/{record_id}", summary="查询设备停机详情")
async def get_equipment_fault_detail_controller(
    record_id: str,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(_QUERY_PERMISSION))],
) -> ResponseSchema[EquipmentFaultOutSchema]:
    """查询一条故障或非工作日历记录的详情与受影响任务。"""
    row = await EquipmentFaultService.get_detail_service(db, auth.tenant_id, record_id)
    if row is None:
        raise HTTPException(status_code=404, detail="设备停机记录不存在")
    return ResponseSchema(data=row, msg="设备停机详情查询成功")
