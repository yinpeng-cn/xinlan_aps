from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class BaseSchema(BaseModel):
    """基础Schema"""

    class Config:
        from_attributes = True


# ==================== 车间/生产线/设备 Schema ====================

class WorkshopSchema(BaseSchema):
    """车间Schema"""
    id: int
    code: str
    name: str
    description: str | None = None


class WorkshopCreateSchema(BaseSchema):
    """车间创建Schema"""
    code: str
    name: str
    description: str | None = None


class ProductionLineSchema(BaseSchema):
    """生产线Schema"""
    id: int
    code: str
    name: str
    workshop_code: str
    description: str | None = None


class EquipmentSchema(BaseSchema):
    """设备Schema"""
    id: int
    code: str
    name: str
    line_code: str
    type: str
    fixed_product: str | None = None
    capacity_per_hour: float = 100.0
    is_active: bool = True
    is_fault: bool = False
    load: float = 0.0  # 负荷率


class EquipmentTreeSchema(BaseSchema):
    """设备树Schema"""
    code: str
    name: str
    type: str
    fixed_product: str | None = None
    load: float = 0.0
    fault: bool = False


class ProductionLineTreeSchema(BaseSchema):
    """生产线树Schema"""
    code: str
    name: str
    expanded: bool = True
    equipments: list[EquipmentTreeSchema] = []


class WorkshopTreeSchema(BaseSchema):
    """车间树Schema"""
    code: str
    name: str
    load: float = 0.0
    expanded: bool = True
    lines: list[ProductionLineTreeSchema] = []


# ==================== 产品/物料/客户 Schema ====================

class ProductSchema(BaseSchema):
    """产品Schema"""
    id: int
    code: str
    name: str
    spec: str | None = None
    unit: str = "米"


class MaterialSchema(BaseSchema):
    """物料Schema"""
    id: int
    code: str
    name: str
    current_stock: float = 0.0
    safety_stock: float = 0.0
    in_transit: float = 0.0
    eta_date: datetime | None = None


class CustomerSchema(BaseSchema):
    """客户Schema"""
    id: int
    code: str
    name: str
    level: str = "C"


# ==================== 订单 Schema ====================

class OrderSchema(BaseSchema):
    """订单Schema"""
    id: int
    order_no: str
    customer_code: str
    customer_name: str
    customer_level: str = "C"
    product_code: str
    product_name: str
    quantity: float
    delivery_date: datetime
    amount: float = 0.0
    priority_score: float = 0.0
    material_ready: bool = False
    status: str = "pending"
    process_type: str = "dyeing"
    selected: bool = False  # 前端用


class OrderCreateSchema(BaseSchema):
    """订单创建Schema"""
    order_no: str
    customer_code: str
    customer_name: str
    customer_level: str = "C"
    product_code: str
    product_name: str
    quantity: float
    delivery_date: datetime
    amount: float = 0.0
    process_type: str = "dyeing"


class OrderPriorityDetailSchema(BaseSchema):
    """订单优先级详情Schema"""
    date_score: float = 0.0
    customer_score: float = 0.0
    amount_score: float = 0.0
    payment_score: float = 0.0
    material_score: float = 0.0
    total_score: float = 0.0


# ==================== 任务 Schema ====================

class TaskSchema(BaseSchema):
    """任务Schema"""
    id: int
    order_no: str
    order_id: int
    equipment_code: str
    equipment_name: str
    process_type: str
    planned_start: datetime
    planned_end: datetime
    quantity: float
    priority_score: float = 0.0
    conflict: bool = False
    conflict_reason: str | None = None
    violation: bool = False
    violation_reason: str | None = None
    scenario_id: int | None = None
    depends_on: str | None = None
    status: str = "planned"
    # 前端用
    left: int = 0
    width: int = 0
    product: str = ""
    customer: str = ""


class TaskCreateSchema(BaseSchema):
    """任务创建Schema"""
    order_no: str
    order_id: int
    equipment_code: str
    equipment_name: str
    process_type: str
    planned_start: datetime
    planned_end: datetime
    quantity: float
    priority_score: float = 0.0
    depends_on: str | None = None


class TaskAdjustSchema(BaseSchema):
    """任务调整Schema"""
    task_id: int
    new_start: datetime
    new_end: datetime
    reason: str


class TaskMoveSchema(BaseSchema):
    """任务移动Schema"""
    task_id: int
    new_equipment_code: str
    reason: str


class TaskSplitSchema(BaseSchema):
    """任务拆分Schema"""
    task_id: int
    split_quantity: float
    reason: str


# ==================== 方案 Schema ====================

class ScenarioSchema(BaseSchema):
    """方案Schema"""
    id: int
    name: str
    description: str | None = None
    params_json: str | None = None
    is_active: bool = True
    is_current: bool = False
    created_time: datetime


class ScenarioCreateSchema(BaseSchema):
    """方案创建Schema"""
    name: str
    description: str | None = None
    params_json: str | None = None


class ScenarioCompareSchema(BaseSchema):
    """方案对比Schema"""
    id: int
    name: str
    on_time_rate: float = 0.0
    utilization: float = 0.0
    conflict_count: int = 0
    total_tasks: int = 0


# ==================== 审计日志 Schema ====================

class AuditLogSchema(BaseSchema):
    """审计日志Schema"""
    id: int
    task_id: int
    order_no: str
    operation_type: str
    operation_desc: str
    old_value: str | None = None
    new_value: str | None = None
    user_id: int
    user_name: str
    is_violation: bool = False
    created_time: datetime


# ==================== 设备故障 Schema ====================

class EquipmentFaultSchema(BaseSchema):
    """设备故障Schema"""
    id: int
    equipment_code: str
    start_time: datetime
    end_time: datetime | None = None
    reason: str | None = None
    is_resolved: bool = False


class EquipmentFaultCreateSchema(BaseSchema):
    """设备故障创建Schema"""
    equipment_code: str
    start_time: datetime
    end_time: datetime | None = None
    reason: str | None = None


# ==================== 物料预警 Schema ====================

class MaterialAlertSchema(BaseSchema):
    """物料预警Schema"""
    id: int
    order_no: str
    product_code: str
    material_code: str
    material_name: str
    required_qty: float
    available_qty: float
    gap_qty: float
    eta_date: datetime | None = None


# ==================== 历史记录 Schema ====================

class HistoryRecordSchema(BaseSchema):
    """历史记录Schema"""
    id: int
    scenario_id: int
    product_code: str
    product_name: str
    order_scale: str
    scenario_type: str
    solution: str
    result: str
    success: bool = True
    tags: str | None = None
    similarity: float = 0.0  # 前端用
    date: str = ""  # 前端用


class HistoryQuerySchema(BaseSchema):
    """历史查询Schema"""
    product: str | None = None
    scale: str | None = None
    type: str | None = None


# ==================== 排程参数 Schema ====================

class ScheduleParamsSchema(BaseSchema):
    """排程参数Schema"""
    start_date: str
    end_date: str
    date_weight: int = 30
    customer_weight: int = 25
    amount_weight: int = 20
    payment_weight: int = 15
    material_weight: int = 10
    enforce_fixed_match: bool = True
    material_constraint: bool = True
    optimize_continuity: bool = True


class ScheduleResultSchema(BaseSchema):
    """排程结果Schema"""
    scheduled: int = 0
    material_issues: int = 0
    on_time_rate: float = 0.0
    utilization: float = 0.0


# ==================== 紧急插单 Schema ====================

class RushOrderSchema(BaseSchema):
    """紧急订单Schema"""
    no: str
    level: str = "A"
    deadline: str
    product: str
    qty: float = 0.0
    process: str = "dyeing"


class RushAnalysisSchema(BaseSchema):
    """插单分析Schema"""
    impact_orders: list[dict] = []
    suggest_time: str = ""
    total_delay: int = 0
    suggest_equipment: str = ""


# ==================== 仪表盘 Schema ====================

class DashboardStatsSchema(BaseSchema):
    """仪表盘统计Schema"""
    pending: int = 0
    scheduled: int = 0
    completed: int = 0
    utilization: float = 0.0
    conflicts: int = 0
    material_alerts: int = 0


class AlertItemSchema(BaseSchema):
    """预警项Schema"""
    id: int
    type: str
    title: str
    desc: str
    time: str


# ==================== 配置 Schema ====================

class ConfigSchema(BaseSchema):
    """配置Schema"""
    id: int
    config_key: str
    config_value: str
    config_type: str = "string"
    description: str | None = None


class ConfigUpdateSchema(BaseSchema):
    """配置更新Schema"""
    config_value: str
