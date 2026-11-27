from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import ResponseSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .schema import (
    BeamCreate,
    BeamUpdate,
    CalendarCreate,
    CalendarDefinitionSave,
    CalendarQuery,
    CalendarUpdate,
    OccupancyQuery,
    ShiftTemplateCreate,
    ShiftTemplateUpdate,
    CombCreate,
    CombUpdate,
    ResourceQuery,
)
from .service import ResourceService
from .schema import BeamHistoryImport, BeamLifecycleEvent
from .beam_history import import_history
from .beam_lifecycle import apply_beam_event

ResourceRouter = APIRouter(route_class=OperationLogRoute, tags=["Xinlan资源管理"])


@ResourceRouter.get("/shift-templates", summary="查询班次模板")
async def list_shift_templates(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:calendar:query"]))],
) -> ResponseSchema[list[dict]]:
    return ResponseSchema(data=await ResourceService.shift_templates(db, auth.tenant_id), msg="班次模板查询成功")


@ResourceRouter.get("/shift-templates/resource-options", summary="查询班次模板资源选项")
async def get_shift_template_resource_options(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:calendar:query"]))],
) -> ResponseSchema[dict]:
    return ResponseSchema(
        data=await ResourceService.shift_template_resource_options(db, auth.tenant_id),
        msg="班次模板资源选项查询成功",
    )


@ResourceRouter.post("/shift-templates", summary="新增班次模板")
async def create_shift_template(
    data: ShiftTemplateCreate,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:calendar:create"]))],
) -> ResponseSchema[dict]:
    return ResponseSchema(
        data=await ResourceService.save_shift_template(db, auth.tenant_id, data, user_id=auth.user.id if auth.user else None),
        msg="班次模板新增成功",
    )


@ResourceRouter.put("/shift-templates/{row_id}", summary="修改班次模板")
async def update_shift_template(
    row_id: int,
    data: ShiftTemplateUpdate,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:calendar:update"]))],
) -> ResponseSchema[dict]:
    result = await ResourceService.save_shift_template(db, auth.tenant_id, data, row_id, auth.user.id if auth.user else None)
    if result is None:
        raise HTTPException(status_code=404, detail="班次模板不存在")
    return ResponseSchema(data=result, msg="班次模板修改成功")


@ResourceRouter.delete("/shift-templates/{row_id}", summary="删除班次模板")
async def delete_shift_template(
    row_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:calendar:delete"]))],
) -> ResponseSchema[dict]:
    if not await ResourceService.delete_shift_template(db, auth.tenant_id, row_id):
        raise HTTPException(status_code=404, detail="班次模板不存在")
    return ResponseSchema(data={"id": row_id}, msg="班次模板删除成功")


@ResourceRouter.get("/workshops", summary="查询车间列表")
async def list_workshops(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:calendar:query"]))],
) -> ResponseSchema[list[dict]]:
    return ResponseSchema(data=await ResourceService.workshops(db, auth.tenant_id), msg="车间列表查询成功")


@ResourceRouter.get("/workshop-calendars", summary="查询车间日历")
async def list_calendars(query: Annotated[CalendarQuery, Depends()], db: Annotated[AsyncSession, Depends(db_getter)], auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:calendar:query"]))]) -> ResponseSchema[list[dict]]:
    return ResponseSchema(data=await ResourceService.calendars(db, auth.tenant_id, query), msg="车间日历查询成功")


@ResourceRouter.post("/workshop-calendars", summary="新增车间日历")
async def create_calendar(data: CalendarCreate, db: Annotated[AsyncSession, Depends(db_getter)], auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:calendar:create"]))]) -> ResponseSchema[dict]:
    return ResponseSchema(data=await ResourceService.create_calendar(db, auth.tenant_id, data), msg="车间日历新增成功")


@ResourceRouter.post("/workshop-calendars/bulk", summary="按资源保存日历定义")
async def save_calendar_definition(data: CalendarDefinitionSave, db: Annotated[AsyncSession, Depends(db_getter)], auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:calendar:update"]))]) -> ResponseSchema[dict]:
    return ResponseSchema(
        data=await ResourceService.save_calendar_definition(
            db, auth.tenant_id, data, user_id=auth.user.id if auth.user else None
        ),
        msg="资源日历保存成功",
    )


@ResourceRouter.delete("/workshop-calendars/definition", summary="删除资源日历定义")
async def delete_calendar_definition(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:calendar:delete"]))],
    resource_type: str = Query(default="WORKSHOP"),
    resource_code: str = Query(..., min_length=1),
    calendar_type: str = Query(default="WORK"),
) -> ResponseSchema[dict]:
    return ResponseSchema(
        data=await ResourceService.delete_calendar_definition(
            db, auth.tenant_id, resource_type, resource_code, calendar_type
        ),
        msg="资源日历删除成功",
    )


@ResourceRouter.put("/workshop-calendars/{row_id}", summary="修改车间日历")
async def update_calendar(row_id: int, data: CalendarUpdate, db: Annotated[AsyncSession, Depends(db_getter)], auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:calendar:update"]))]) -> ResponseSchema[dict]:
    result = await ResourceService.update_calendar(db, auth.tenant_id, row_id, data)
    if result is None:
        raise HTTPException(status_code=404, detail="车间日历不存在")
    return ResponseSchema(data=result, msg="车间日历修改成功")


@ResourceRouter.delete("/workshop-calendars/{row_id}", summary="删除车间日历")
async def delete_calendar(row_id: int, db: Annotated[AsyncSession, Depends(db_getter)], auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:calendar:delete"]))]) -> ResponseSchema[dict]:
    if not await ResourceService.delete_calendar(db, auth.tenant_id, row_id):
        raise HTTPException(status_code=404, detail="车间日历不存在")
    return ResponseSchema(data={"id": row_id}, msg="车间日历删除成功")


@ResourceRouter.post("/workshop-calendars/sync", summary="同步车间日历")
async def sync_calendars(db: Annotated[AsyncSession, Depends(db_getter)], auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:calendar:query"]))]) -> ResponseSchema[dict]:
    return ResponseSchema(data=await ResourceService.sync_workshop_calendars(db, auth.tenant_id), msg="车间日历同步成功")


@ResourceRouter.get("/beams", summary="查询织轴台账")
async def list_beams(query: Annotated[ResourceQuery, Depends()], db: Annotated[AsyncSession, Depends(db_getter)], auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:beam:query"]))]) -> ResponseSchema[list[dict]]:
    return ResponseSchema(data=await ResourceService.beams(db, auth.tenant_id, query), msg="织轴台账查询成功")


@ResourceRouter.get("/beams/forecast", summary="查询织轴需求预测")
async def beam_forecast(db: Annotated[AsyncSession, Depends(db_getter)], auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:beam:query"]))], days: int | None = Query(None, ge=1, le=30)) -> ResponseSchema[dict]:
    return ResponseSchema(data=await ResourceService.beam_forecast(db, auth.tenant_id, days), msg="织轴需求预测查询成功")


@ResourceRouter.get("/beams/form-options", summary="查询织轴表单选项")
async def beam_form_options(db: Annotated[AsyncSession, Depends(db_getter)], auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:beam:query"]))]) -> ResponseSchema[dict]:
    return ResponseSchema(data=await ResourceService.beam_form_options(db, auth.tenant_id), msg="织轴表单选项查询成功")


@ResourceRouter.get("/beams/meters-baseline", summary="查询织轴单轴米数基准")
async def beam_meters_baseline(db: Annotated[AsyncSession, Depends(db_getter)], auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:beam:query"]))]) -> ResponseSchema[dict]:
    return ResponseSchema(data=await ResourceService.beam_meters_baseline(db, auth.tenant_id), msg="织轴单轴米数基准查询成功")


@ResourceRouter.get("/beams/occupancy", summary="查询织轴占用计划")
async def beam_occupancy(query: Annotated[OccupancyQuery, Depends()], db: Annotated[AsyncSession, Depends(db_getter)], auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:beam:query"]))]) -> ResponseSchema[dict]:
    return ResponseSchema(data=await ResourceService.beam_occupancy(db, auth.tenant_id, query.week_start), msg="织轴占用计划查询成功")


@ResourceRouter.get("/beams/{row_id}", summary="查询织轴详情")
async def get_beam(row_id: int, db: Annotated[AsyncSession, Depends(db_getter)], auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:beam:query"]))]) -> ResponseSchema[dict]:
    rows = await ResourceService.beams(
        db,
        auth.tenant_id,
        ResourceQuery(keyword=None, status=None, workshop_id=None, view=None),
    )
    result = next((row for row in rows if row["id"] == row_id), None)
    if result is None:
        raise HTTPException(status_code=404, detail="织轴不存在")
    return ResponseSchema(data=result, msg="织轴详情查询成功")


@ResourceRouter.post("/beams", summary="新增织轴")
async def create_beam(data: BeamCreate, db: Annotated[AsyncSession, Depends(db_getter)], auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:beam:create"]))]) -> ResponseSchema[dict]:
    return ResponseSchema(data=await ResourceService.save_beam(db, auth.tenant_id, data, operator_id=auth.user.id if auth.user else None), msg="织轴新增成功")


@ResourceRouter.put("/beams/{row_id}", summary="修改织轴")
async def update_beam(row_id: int, data: BeamUpdate, db: Annotated[AsyncSession, Depends(db_getter)], auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:beam:update"]))]) -> ResponseSchema[dict]:
    result = await ResourceService.save_beam(db, auth.tenant_id, data, row_id)
    if result is None:
        raise HTTPException(status_code=404, detail="织轴不存在")
    return ResponseSchema(data=result, msg="织轴修改成功")


@ResourceRouter.delete("/beams/{row_id}", summary="删除织轴")
async def delete_beam(row_id: int, db: Annotated[AsyncSession, Depends(db_getter)], auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:beam:delete"]))]) -> ResponseSchema[dict]:
    if not await ResourceService.delete_beam(db, auth.tenant_id, row_id):
        raise HTTPException(status_code=404, detail="织轴不存在")
    return ResponseSchema(data={"id": row_id}, msg="织轴删除成功")


@ResourceRouter.get("/reeds", summary="查询钢筘台账")
async def list_reeds(query: Annotated[ResourceQuery, Depends()], db: Annotated[AsyncSession, Depends(db_getter)], auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:reed:query"]))]) -> ResponseSchema[list[dict]]:
    return ResponseSchema(data=await ResourceService.combs(db, auth.tenant_id, query), msg="钢筘台账查询成功")


@ResourceRouter.post("/reeds", summary="新增钢筘")
async def create_reed(data: CombCreate, db: Annotated[AsyncSession, Depends(db_getter)], auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:reed:create"]))]) -> ResponseSchema[dict]:
    return ResponseSchema(data=await ResourceService.save_comb(db, auth.tenant_id, data), msg="钢筘新增成功")


@ResourceRouter.put("/reeds/{row_id}", summary="修改钢筘")
async def update_reed(row_id: int, data: CombUpdate, db: Annotated[AsyncSession, Depends(db_getter)], auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:reed:update"]))]) -> ResponseSchema[dict]:
    result = await ResourceService.save_comb(db, auth.tenant_id, data, row_id)
    if result is None:
        raise HTTPException(status_code=404, detail="钢筘不存在")
    return ResponseSchema(data=result, msg="钢筘修改成功")


@ResourceRouter.delete("/reeds/{row_id}", summary="删除钢筘")
async def delete_reed(row_id: int, db: Annotated[AsyncSession, Depends(db_getter)], auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:reed:delete"]))]) -> ResponseSchema[dict]:
    if not await ResourceService.delete_comb(db, auth.tenant_id, row_id):
        raise HTTPException(status_code=404, detail="钢筘不存在")
    return ResponseSchema(data={"id": row_id}, msg="钢筘删除成功")


@ResourceRouter.post("/beams/history/import", summary="幂等导入实际历史用轴")
async def import_beam_history(
    data: BeamHistoryImport,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:beam:update"]))],
) -> ResponseSchema[dict]:
    try:
        result = await import_history(db, auth.tenant_id, data.rows, auth.user.id if auth.user else None)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return ResponseSchema(data=result, msg="历史用轴导入成功")


@ResourceRouter.post("/beams/{row_id}/events", summary="登记织轴实际生命周期事件")
async def beam_lifecycle_event(
    row_id: int, data: BeamLifecycleEvent,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:beam:update"]))],
) -> ResponseSchema[dict]:
    from app.utils.system_param_util import get_json_param
    from .service import beam_turnover_buffer_minutes
    rules = await get_json_param("xinlan_operational_rules", db, tenant_id=auth.tenant_id)
    hours = (rules or {}).get("resource", {}).get("beam_turnaround_hours")
    buffer = beam_turnover_buffer_minutes(hours, 0) if hours is not None else None
    try:
        result = await apply_beam_event(db, auth.tenant_id, row_id, data, auth.user.id if auth.user else None, buffer)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return ResponseSchema(data=result, msg="织轴实际事件已登记")
