from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import ResponseSchema
from app.core.dependencies import AuthPermission, db_getter
from app.core.router_class import OperationLogRoute

from .schema import (
    MachineLoadQuery,
    ScheduleAdjustSchema,
    ScheduleManualAdjustBatchSchema,
    ScheduleConfirmSchema,
    ScheduleGenerateSchema,
    ScheduleInsertAnalysisSchema,
    ScheduleLockSchema,
    ScheduleUnlockBatchSchema,
    ScheduleQuery,
    ScheduleDispatchReceiptSchema,
    MesReceiptSchema,
)
from .service import ScheduleService

ScheduleRouter = APIRouter(
    route_class=OperationLogRoute,
    prefix="/schedules",
    tags=["Xinlan计划排产"],
)

_QUERY = ["module_xinlan:schedule:query"]


@ScheduleRouter.post("/dispatch-resource-receipts", summary="只读校验MES下发资源预占事实")
async def dispatch_resource_receipts_controller(
    data: ScheduleDispatchReceiptSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(_QUERY))],
) -> ResponseSchema[dict]:
    from .dispatch_receipt import database_dispatch_receipts
    return ResponseSchema(data=await database_dispatch_receipts(db, auth.tenant_id, data.batch_nos))


@ScheduleRouter.post("/mes-export", summary="导出Oracle排产任务CSV（不写Oracle、不建下发记录）")
async def export_mes_csv_controller(
    data: ScheduleDispatchReceiptSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:dispatch"]))],
    preview: bool = False,
) -> ResponseSchema[dict]:
    from .mes_export import export_mes_csv
    return ResponseSchema(data=await export_mes_csv(db, auth.tenant_id, data.batch_nos, preview,
                                                    auth.user.id if auth.user else None,
                                                    persist_records=False))


@ScheduleRouter.post("/mes-send", summary="下发MES：把派工内容写入Oracle排产表（经Node-RED）")
async def send_mes_controller(
    data: ScheduleDispatchReceiptSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:dispatch"]))],
) -> ResponseSchema[dict]:
    from .mes_send import send_mes
    return ResponseSchema(data=await send_mes(db, auth.tenant_id, data.batch_nos, auth.user.id if auth.user else None))


@ScheduleRouter.post("/mes-verify", summary="只读核对APS批次与ERP排产表是否一一对应")
async def verify_mes_controller(
    data: ScheduleDispatchReceiptSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(_QUERY))],
) -> ResponseSchema[dict]:
    from app.core.exceptions import CustomException
    from .mes_numbering import NumberingUnavailable
    from .mes_verify import verify_batches
    try:
        return ResponseSchema(data=await verify_batches(db, auth.tenant_id, data.batch_nos))
    except NumberingUnavailable as exc:
        raise CustomException(msg=exc.msg, status_code=503) from None


@ScheduleRouter.get("/mes-dispatches", summary="查询持久化MES下发包及真实回执")
async def mes_dispatch_history_controller(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(_QUERY))],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
) -> ResponseSchema[dict]:
    from .mes_dispatch import history
    return ResponseSchema(data=await history(db, auth.tenant_id, page, page_size))


@ScheduleRouter.get("/mes-dispatches/{dispatch_no}", summary="查询单个MES下发包详情")
async def mes_dispatch_detail_controller(
    dispatch_no: str,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(_QUERY))],
) -> ResponseSchema[dict]:
    from .mes_dispatch import detail
    row = await detail(db, auth.tenant_id, dispatch_no)
    if row is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="MES下发记录不存在")
    return ResponseSchema(data=row)


@ScheduleRouter.post("/mes-preparation-status", summary="查询领纱整经状态：领纱按WMS出库明细判定，整经缺省按完成展示")
async def mes_preparation_status_controller(
    data: ScheduleDispatchReceiptSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(_QUERY))],
) -> ResponseSchema[dict]:
    from .mes_dispatch import preparation_status
    return ResponseSchema(data=await preparation_status(db,auth.tenant_id,data.batch_nos))


@ScheduleRouter.post("/mes-receipts", summary="预留领纱/整经真实状态回执接口")
async def mes_receipt_controller(
    data: MesReceiptSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:dispatch"]))],
) -> ResponseSchema[dict]:
    from .mes_dispatch import receive
    return ResponseSchema(data=await receive(db,auth.tenant_id,data,auth.user.id if auth.user else None))


@ScheduleRouter.post("/mes-dispatches/{dispatch_no}/retry", summary="重新导出原派工CSV或重试失败项，保持派工标识")
async def mes_retry_controller(
    dispatch_no: str,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:dispatch"]))],
) -> ResponseSchema[dict]:
    from .mes_dispatch import retry
    return ResponseSchema(data=await retry(db,auth.tenant_id,dispatch_no,auth.user.id if auth.user else None))


@ScheduleRouter.post("/generate", summary="生成试排方案")
async def generate_schedule_plan_controller(
    data: ScheduleGenerateSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:generate"]))],
) -> ResponseSchema[dict]:
    """从本地批次、工艺、设备和日历生成一份可追溯的试排方案。"""
    result = await ScheduleService.generate_plan(
        db, auth.tenant_id, data, auth.user.id if auth.user else None
    )
    return ResponseSchema(data=result, msg="试排方案生成成功")


@ScheduleRouter.get("/overview", summary="查询联动排产总览")
async def get_schedule_overview_controller(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(_QUERY))],
) -> ResponseSchema[dict]:
    return ResponseSchema(data=await ScheduleService.overview(db, auth.tenant_id), msg="联动排产总览查询成功")


@ScheduleRouter.post("/insert-analysis", summary="插单分析")
async def analyze_schedule_insert_controller(
    data: ScheduleInsertAnalysisSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:insert_analysis"]))],
) -> ResponseSchema[dict]:
    """冻结已锁计划后试算插单窗口；本接口不会创建或修改排产数据。"""
    return ResponseSchema(
        data=await ScheduleService.analyze_insert(db, auth.tenant_id, data),
        msg="插单分析完成",
    )


@ScheduleRouter.get("/machine-load", summary="设备负荷")
async def get_machine_load_controller(
    query: Annotated[MachineLoadQuery, Depends()],
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:load"]))],
) -> ResponseSchema[list[dict]]:
    """按时间窗口计算每台设备的计划工时、锁定工时和负荷率。"""
    return ResponseSchema(
        data=await ScheduleService.get_machine_load(
            db, auth.tenant_id, query.from_at, query.to_at, query.plan_id, query.plan_id_list()
        ),
        msg="设备负荷查询成功",
    )


@ScheduleRouter.get("/plans", summary="查询排产方案")
async def list_schedule_plans_controller(
    query: Annotated[ScheduleQuery, Depends()],
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(_QUERY))],
) -> ResponseSchema[list[dict]]:
    return ResponseSchema(
        data=await ScheduleService.list_plans(db, auth.tenant_id, query.plan_id, query.status),
        msg="排产方案查询成功",
    )


@ScheduleRouter.get("/tasks", summary="查询排产任务")
async def list_schedule_tasks_controller(
    query: Annotated[ScheduleQuery, Depends()],
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(_QUERY))],
) -> ResponseSchema[list[dict]]:
    return ResponseSchema(
        data=await ScheduleService.list_tasks(
            db,
            auth.tenant_id,
            query.plan_id,
            query.status,
            query.workshop,
            query.include,
            query.plan_id_list(),
        ),
        msg="排产任务查询成功",
    )


@ScheduleRouter.get("/tasks/{task_id}/dye-resources", summary="查询染色任务资源详情")
async def get_dye_task_resources_controller(
    task_id: int,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(_QUERY))],
) -> ResponseSchema[dict]:
    """读取染色任务详情页需要的真实纱线、织轴和下游任务数据。"""
    return ResponseSchema(
        data=await ScheduleService.get_dye_resources(db, auth.tenant_id, task_id),
        msg="染色任务资源详情查询成功",
    )


@ScheduleRouter.post("/plans/{plan_id}/confirm", summary="确认排产方案")
async def confirm_schedule_plan_controller(
    plan_id: int,
    data: ScheduleConfirmSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:confirm"]))],
) -> ResponseSchema[dict]:
    result = await ScheduleService.confirm_plan(db, auth.tenant_id, plan_id, data, auth.user.id if auth.user else None)
    return ResponseSchema(data=result, msg="排产方案确认成功")


@ScheduleRouter.post("/tasks/adjust-batch", summary="事务保存甘特图人工调整")
async def adjust_schedule_tasks_controller(
    data: ScheduleManualAdjustBatchSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:adjust"]))],
) -> ResponseSchema[dict]:
    roles = [getattr(role, "name", "") for role in (getattr(auth.user, "roles", None) or [])]
    result = await ScheduleService.adjust_tasks(
        db, auth.tenant_id, data, auth.user.id if auth.user else None, roles,
    )
    return ResponseSchema(data=result, msg="人工调整已保存")


@ScheduleRouter.put("/tasks/{task_id}", summary="调整排产任务")
async def adjust_schedule_task_controller(
    task_id: int,
    data: ScheduleAdjustSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:adjust"]))],
) -> ResponseSchema[dict]:
    result = await ScheduleService.adjust_task(
        db,
        auth.tenant_id,
        task_id,
        data,
        auth.user.id if auth.user else None,
        [getattr(role, "name", "") for role in (getattr(auth.user, "roles", None) or [])],
    )
    return ResponseSchema(data=result, msg="排产任务调整成功")


@ScheduleRouter.get("/unlock-requests", summary="查询持久化解锁审批")
async def unlock_requests_controller(
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(_QUERY))],
) -> ResponseSchema[list[dict]]:
    from .unlock_approval import history
    return ResponseSchema(data=await history(db,auth.tenant_id))


@ScheduleRouter.post("/unlock-requests", summary="申请解锁，保留所有资源预占")
async def submit_unlock_request_controller(
    data: ScheduleUnlockBatchSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(_QUERY))],
) -> ResponseSchema[dict]:
    from .unlock_approval import submit
    return ResponseSchema(data=await submit(db,auth.tenant_id,data,auth.user.id if auth.user else None))


@ScheduleRouter.post("/unlock-requests/{request_no}/decision", summary="审批后事务释放资源或驳回")
async def decide_unlock_request_controller(
    request_no: str,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:unlock"]))],
    approve: bool = True,
) -> ResponseSchema[dict]:
    from .unlock_approval import decide
    roles=[getattr(role,'name','') for role in (getattr(auth.user,'roles',None) or [])]
    return ResponseSchema(data=await decide(db,auth.tenant_id,request_no,approve,auth.user.id if auth.user else None,roles))


@ScheduleRouter.post("/tasks/unlock-batch", summary="事务解锁多个排产任务")
async def unlock_schedule_tasks_controller(
    data: ScheduleUnlockBatchSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:unlock"]))],
) -> ResponseSchema[dict]:
    roles = [getattr(role, "name", "") for role in (getattr(auth.user, "roles", None) or [])]
    result = await ScheduleService.unlock_tasks(
        db,
        auth.tenant_id,
        data,
        auth.user.id if auth.user else None,
        roles,
    )
    return ResponseSchema(data=result, msg="排产任务批量解锁成功")


@ScheduleRouter.post("/tasks/{task_id}/lock", summary="锁定排产任务")
async def lock_schedule_task_controller(
    task_id: int,
    data: ScheduleLockSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:lock"]))],
) -> ResponseSchema[dict]:
    result = await ScheduleService.lock_task(db, auth.tenant_id, task_id, data, auth.user.id if auth.user else None)
    return ResponseSchema(data=result, msg="排产任务锁定成功")


@ScheduleRouter.post("/tasks/{task_id}/unlock", summary="解锁排产任务")
async def unlock_schedule_task_controller(
    task_id: int,
    data: ScheduleLockSchema,
    db: Annotated[AsyncSession, Depends(db_getter)],
    auth: Annotated[AuthSchema, Depends(AuthPermission(["module_xinlan:schedule:unlock"]))],
) -> ResponseSchema[dict]:
    roles = [getattr(role, "name", "") for role in (getattr(auth.user, "roles", None) or [])]
    result = await ScheduleService.unlock_task(db, auth.tenant_id, task_id, data, auth.user.id if auth.user else None, roles)
    return ResponseSchema(data=result, msg="排产任务解锁成功")
