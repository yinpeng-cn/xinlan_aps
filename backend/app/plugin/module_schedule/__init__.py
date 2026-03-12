"""
辅助排程模块

提供智能排程、甘特图可视化、紧急插单、物料预警、历史学习等功能
"""

from app.plugin.module_schedule.controller import ScheduleRouter
from app.plugin.module_schedule.init_data import init_schedule_data
from app.plugin.module_schedule.model import (
    ScheduleAuditLog,
    ScheduleConfig,
    ScheduleCustomer,
    ScheduleEquipment,
    ScheduleEquipmentFault,
    ScheduleHistoryRecord,
    ScheduleMaterial,
    ScheduleMaterialAlert,
    ScheduleOrder,
    ScheduleProduct,
    ScheduleProductionLine,
    ScheduleScenario,
    ScheduleTask,
    ScheduleWorkshop,
)

__all__ = [
    "ScheduleRouter",
    "init_schedule_data",
    "ScheduleWorkshop",
    "ScheduleProductionLine",
    "ScheduleEquipment",
    "ScheduleProduct",
    "ScheduleMaterial",
    "ScheduleCustomer",
    "ScheduleOrder",
    "ScheduleTask",
    "ScheduleScenario",
    "ScheduleAuditLog",
    "ScheduleEquipmentFault",
    "ScheduleMaterialAlert",
    "ScheduleHistoryRecord",
    "ScheduleConfig",
]
