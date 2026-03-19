from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Path, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.api.v1.module_system.auth.schema import AuthSchema
from app.common.response import SuccessResponse
from app.core.dependencies import AuthPermission
from app.core.router_class import OperationLogRoute


# 排程参数模型
class ScheduleParams(BaseModel):
    schedule_days: int = 60
    date_weight: int = 30
    customer_weight: int = 25
    amount_weight: int = 20
    material_weight: int = 10


# 创建方案请求模型
class CreateScenarioRequest(BaseModel):
    name: str
    description: str | None = None
    params: ScheduleParams | None = None


# 更新方案请求模型
class UpdateScenarioRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    is_current: bool | None = None
    params: ScheduleParams | None = None

from app.plugin.module_schedule.service import (
    AuditService,
    ConfigService,
    DashboardService,
    FaultService,
    GanttService,
    HistoryService,
    MasterDataService,
    MaterialService,
    OrderService,
    RushOrderService,
    ScenarioService,
    ScheduleExecuteService,
    TaskService,
)

# 创建路由
ScheduleRouter = APIRouter(
    route_class=OperationLogRoute,
    tags=["辅助排程"],
)


# ==================== 仪表盘接口 ====================

@ScheduleRouter.get(
    "/dashboard/stats",
    summary="获取仪表盘统计",
    description="获取待排订单数、设备利用率、冲突数等统计数据",
)
async def get_dashboard_stats(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:query"]))],
) -> JSONResponse:
    """获取仪表盘统计数据"""
    from app.core.database import async_db_session
    
    async with async_db_session() as db:
        stats = await DashboardService.get_stats(db)
        return SuccessResponse(data=stats)


@ScheduleRouter.get(
    "/dashboard/alerts",
    summary="获取实时预警",
    description="获取最近的预警信息列表",
)
async def get_dashboard_alerts(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:query"]))],
) -> JSONResponse:
    """获取实时预警"""
    from app.core.database import async_db_session
    
    async with async_db_session() as db:
        alerts = await DashboardService.get_recent_alerts(db)
        return SuccessResponse(data=alerts)


@ScheduleRouter.get(
    "/dashboard/equipment-load",
    summary="获取设备负荷分布",
    description="获取各设备的负荷数据用于图表展示",
)
async def get_equipment_load(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:query"]))],
) -> JSONResponse:
    """获取设备负荷分布"""
    from app.core.database import async_db_session
    
    async with async_db_session() as db:
        load_data = await DashboardService.get_equipment_load(db)
        return SuccessResponse(data=load_data)


# ==================== 甘特图接口 ====================

@ScheduleRouter.get(
    "/gantt/workshop-tree",
    summary="获取车间设备树",
    description="获取车间-生产线-设备的层级结构",
)
async def get_workshop_tree(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:query"]))],
) -> JSONResponse:
    """获取车间设备树"""
    from app.core.database import async_db_session
    
    async with async_db_session() as db:
        tree = await GanttService.get_workshop_tree(db)
        return SuccessResponse(data=tree)


@ScheduleRouter.get(
    "/gantt/tasks",
    summary="获取甘特图任务",
    description="获取指定方案的任务列表用于甘特图展示",
)
async def get_gantt_tasks(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:query"]))],
    scenario_id: str | None = Query(None, description="方案ID,不传则使用当前方案"),
) -> JSONResponse:
    """获取甘特图任务"""
    from app.core.database import async_db_session
    
    # 处理空字符串情况
    sid: int | None = None
    if scenario_id and scenario_id.strip():
        try:
            sid = int(scenario_id)
        except ValueError:
            sid = None
    
    async with async_db_session() as db:
        tasks = await GanttService.get_tasks(db, sid)
        return SuccessResponse(data=tasks)


@ScheduleRouter.post(
    "/gantt/check-conflicts",
    summary="检查任务冲突",
    description="检查指定方案中的任务时间冲突",
)
async def check_conflicts(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:query"]))],
    scenario_id: int | None = Body(None, description="方案ID，不传则检查所有"),
) -> JSONResponse:
    """检查任务冲突"""
    from app.core.database import async_db_session
    
    async with async_db_session() as db:
        conflicts = await GanttService.check_conflicts(db, scenario_id)
        return SuccessResponse(data=conflicts)


# ==================== 订单接口 ====================

@ScheduleRouter.get(
    "/orders/pending",
    summary="获取待排订单",
    description="获取所有待排程的订单列表",
)
async def get_pending_orders(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:query"]))],
) -> JSONResponse:
    """获取待排订单"""
    from app.core.database import async_db_session
    
    async with async_db_session() as db:
        orders = await OrderService.get_pending_orders(db)
        return SuccessResponse(data=orders)


# ==================== 任务接口 ====================

@ScheduleRouter.post(
    "/tasks/adjust",
    summary="调整任务时间",
    description="调整任务的计划开始和结束时间",
)
async def adjust_task(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:edit"]))],
    task_id: int = Body(..., description="任务ID"),
    new_start: str = Body(..., description="新开始时间"),
    new_end: str = Body(..., description="新结束时间"),
    reason: str = Body(..., description="调整原因"),
) -> JSONResponse:
    """调整任务时间"""
    from app.core.database import async_db_session
    from datetime import datetime
    
    async with async_db_session() as db:
        # 兼容 "YYYY-MM-DD HH:mm:ss" 和 ISO 格式
        def parse_dt(s: str) -> datetime:
            s = s.strip()
            # 将空格分隔符替换为 T
            if " " in s and "T" not in s:
                s = s.replace(" ", "T", 1)
            return datetime.fromisoformat(s)
        
        result = await TaskService.adjust_task(
            db, task_id,
            parse_dt(new_start),
            parse_dt(new_end),
            reason,
            auth.user.id,
            auth.user.name,
        )
        return SuccessResponse(data=result)


@ScheduleRouter.post(
    "/tasks/move",
    summary="移动任务设备",
    description="将任务移动到另一台设备",
)
async def move_task(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:edit"]))],
    task_id: int = Body(..., description="任务ID"),
    new_equipment_code: str = Body(..., description="新设备编码"),
    reason: str = Body(..., description="移动原因"),
) -> JSONResponse:
    """移动任务设备"""
    from app.core.database import async_db_session
    
    async with async_db_session() as db:
        result = await TaskService.move_task(
            db, task_id, new_equipment_code, reason,
            auth.user.id, auth.user.name,
        )
        return SuccessResponse(data=result)


# ==================== 方案接口 ====================

@ScheduleRouter.get(
    "/scenarios",
    summary="获取所有方案",
    description="获取所有排程方案列表",
)
async def get_scenarios(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:query"]))],
) -> JSONResponse:
    """获取所有方案"""
    from app.core.database import async_db_session
    
    async with async_db_session() as db:
        scenarios = await ScenarioService.get_all_scenarios(db)
        return SuccessResponse(data=scenarios)


@ScheduleRouter.post(
    "/scenarios",
    summary="创建方案",
    description="创建新的排程方案",
)
async def create_scenario(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:edit"]))],
    request: CreateScenarioRequest,
) -> JSONResponse:
    """创建方案"""
    from app.core.database import async_db_session
    
    async with async_db_session() as db:
        params_dict = request.params.model_dump() if request.params else None
        result = await ScenarioService.create_scenario(db, request.name, request.description, params_dict)
        return SuccessResponse(data=result)


@ScheduleRouter.put(
    "/scenarios/{scenario_id}",
    summary="修改方案",
    description="修改排程方案信息",
)
async def update_scenario(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:edit"]))],
    request: UpdateScenarioRequest,
    scenario_id: int = Path(..., description="方案ID"),
) -> JSONResponse:
    """修改方案"""
    from app.core.database import async_db_session
    
    async with async_db_session() as db:
        params_dict = request.params.model_dump() if request.params else None
        result = await ScenarioService.update_scenario(
            db, scenario_id, request.name, request.description, request.is_current, params_dict
        )
        return SuccessResponse(data=result)


@ScheduleRouter.delete(
    "/scenarios/{scenario_id}",
    summary="删除方案",
    description="删除排程方案",
)
async def delete_scenario(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:edit"]))],
    scenario_id: int = Path(..., description="方案ID"),
) -> JSONResponse:
    """删除方案"""
    from app.core.database import async_db_session
    
    async with async_db_session() as db:
        result = await ScenarioService.delete_scenario(db, scenario_id)
        return SuccessResponse(data=result)


@ScheduleRouter.post(
    "/scenarios/compare",
    summary="对比方案",
    description="对比多个方案的关键指标",
)
async def compare_scenarios(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:query"]))],
    scenario_ids: list[int] = Body(..., description="方案ID列表"),
) -> JSONResponse:
    """对比方案"""
    from app.core.database import async_db_session
    
    async with async_db_session() as db:
        result = await ScenarioService.compare_scenarios(db, scenario_ids)
        return SuccessResponse(data=result)


# ==================== 排程执行接口 ====================

@ScheduleRouter.post(
    "/execute",
    summary="执行一键排程",
    description="根据选中的订单和参数执行智能排程",
)
async def execute_schedule(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:execute"]))],
    order_ids: list[int] = Body(..., description="选中的订单ID列表"),
    params: dict[str, Any] = Body(..., description="排程参数"),
) -> JSONResponse:
    """执行一键排程"""
    from app.core.database import async_db_session
    
    async with async_db_session() as db:
        result = await ScheduleExecuteService.execute(db, order_ids, params)
        return SuccessResponse(data=result)


# ==================== 紧急插单接口 ====================

@ScheduleRouter.post(
    "/rush/analyze",
    summary="分析插单影响",
    description="分析紧急插单对现有排程的影响",
)
async def analyze_rush_order(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:query"]))],
    rush_order: dict[str, Any] = Body(..., description="紧急订单信息"),
) -> JSONResponse:
    """分析插单影响"""
    from app.core.database import async_db_session
    
    async with async_db_session() as db:
        result = await RushOrderService.analyze_impact(db, rush_order)
        return SuccessResponse(data=result)


@ScheduleRouter.post(
    "/rush/confirm",
    summary="确认插单",
    description="确认紧急插单并执行局部重排",
)
async def confirm_rush_order(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:execute"]))],
    rush_order: dict[str, Any] = Body(..., description="紧急订单信息"),
) -> JSONResponse:
    """确认插单"""
    from app.core.database import async_db_session
    
    async with async_db_session() as db:
        result = await RushOrderService.confirm_rush(db, rush_order, auth.user.id)
        return SuccessResponse(data=result)


# ==================== 物料接口 ====================

@ScheduleRouter.get(
    "/material/alerts",
    summary="获取物料预警",
    description="获取物料缺料预警列表",
)
async def get_material_alerts(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:query"]))],
) -> JSONResponse:
    """获取物料预警"""
    from app.core.database import async_db_session
    
    async with async_db_session() as db:
        alerts = await MaterialService.get_alerts(db)
        return SuccessResponse(data=alerts)


@ScheduleRouter.get(
    "/material/forecast",
    summary="获取物料需求展望",
    description="获取未来物料需求预测",
)
async def get_material_forecast(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:query"]))],
) -> JSONResponse:
    """获取物料需求展望"""
    from app.core.database import async_db_session
    
    async with async_db_session() as db:
        forecast = await MaterialService.get_forecast(db)
        return SuccessResponse(data=forecast)


# ==================== 历史接口 ====================

@ScheduleRouter.post(
    "/history/search",
    summary="搜索历史场景",
    description="根据条件搜索相似的历史排程场景",
)
async def search_history(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:query"]))],
    product: str | None = Body(None, description="产品编码"),
    scale: str | None = Body(None, description="订单规模"),
    type: str | None = Body(None, description="场景类型"),
) -> JSONResponse:
    """搜索历史场景"""
    from app.core.database import async_db_session
    
    async with async_db_session() as db:
        records = await HistoryService.search(db, product, scale, type)
        return SuccessResponse(data=records)


# ==================== 审计日志接口 ====================

@ScheduleRouter.get(
    "/audit/logs",
    summary="获取审计日志",
    description="获取排程操作审计日志",
)
async def get_audit_logs(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:query"]))],
    task_id: str | None = Query(None, description="任务ID,不传则获取全部"),
    limit: int = Query(50, description="返回条数限制"),
) -> JSONResponse:
    """获取审计日志"""
    from app.core.database import async_db_session
    
    # 处理空字符串情况
    tid: int | None = None
    if task_id and task_id.strip():
        try:
            tid = int(task_id)
        except ValueError:
            tid = None
    
    async with async_db_session() as db:
        logs = await AuditService.get_logs(db, tid, limit)
        return SuccessResponse(data=logs)


# ==================== 故障接口 ====================

@ScheduleRouter.get(
    "/faults/active",
    summary="获取活跃故障",
    description="获取当前未解决的设备故障",
)
async def get_active_faults(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:query"]))],
) -> JSONResponse:
    """获取活跃故障"""
    from app.core.database import async_db_session
    
    async with async_db_session() as db:
        faults = await FaultService.get_active_faults(db)
        return SuccessResponse(data=faults)


@ScheduleRouter.post(
    "/faults/report",
    summary="报告设备故障",
    description="报告设备故障信息",
)
async def report_fault(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:edit"]))],
    equipment_code: str = Body(..., description="设备编码"),
    start_time: str = Body(..., description="故障开始时间"),
    end_time: str | None = Body(None, description="故障结束时间"),
    reason: str | None = Body(None, description="故障原因"),
) -> JSONResponse:
    """报告设备故障"""
    from app.core.database import async_db_session
    from datetime import datetime
    
    async with async_db_session() as db:
        result = await FaultService.report_fault(
            db, equipment_code,
            datetime.fromisoformat(start_time),
            datetime.fromisoformat(end_time) if end_time else None,
            reason,
        )
        return SuccessResponse(data=result)


# ==================== 主数据接口 ====================

@ScheduleRouter.get(
    "/master/orders",
    summary="获取主数据订单",
    description="获取基础数据中的订单列表",
)
async def get_master_orders(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:query"]))],
) -> JSONResponse:
    """获取主数据订单"""
    from app.core.database import async_db_session
    
    async with async_db_session() as db:
        orders = await MasterDataService.get_orders(db)
        return SuccessResponse(data=orders)


@ScheduleRouter.get(
    "/master/equipments",
    summary="获取主数据设备",
    description="获取基础数据中的设备列表",
)
async def get_master_equipments(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:query"]))],
) -> JSONResponse:
    """获取主数据设备"""
    from app.core.database import async_db_session
    
    async with async_db_session() as db:
        equipments = await MasterDataService.get_equipments(db)
        return SuccessResponse(data=equipments)


@ScheduleRouter.get(
    "/master/materials",
    summary="获取主数据物料",
    description="获取基础数据中的物料列表",
)
async def get_master_materials(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:query"]))],
) -> JSONResponse:
    """获取主数据物料"""
    from app.core.database import async_db_session
    
    async with async_db_session() as db:
        materials = await MasterDataService.get_materials(db)
        return SuccessResponse(data=materials)


# ==================== 配置接口 ====================

@ScheduleRouter.get(
    "/configs",
    summary="获取排程配置",
    description="获取所有排程相关配置",
)
async def get_configs(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:query"]))],
) -> JSONResponse:
    """获取排程配置"""
    from app.core.database import async_db_session
    
    async with async_db_session() as db:
        configs = await ConfigService.get_all_configs(db)
        return SuccessResponse(data=configs)


@ScheduleRouter.post(
    "/configs/update",
    summary="更新排程配置",
    description="更新指定配置项的值",
)
async def update_config(
    auth: Annotated[AuthSchema, Depends(AuthPermission(["plugin:schedule:edit"]))],
    key: str = Body(..., description="配置键"),
    value: str = Body(..., description="配置值"),
) -> JSONResponse:
    """更新排程配置"""
    from app.core.database import async_db_session
    
    async with async_db_session() as db:
        result = await ConfigService.update_config(db, key, value)
        return SuccessResponse(data=result)
