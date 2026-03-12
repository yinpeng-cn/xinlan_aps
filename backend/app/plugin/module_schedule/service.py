import json
import random
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import desc  # noqa
from sqlalchemy.ext.asyncio import AsyncSession

from app.plugin.module_schedule.crud import (
    audit_log_crud,
    config_crud,
    customer_crud,
    db_create,
    db_get_by_id,
    db_update,
    equipment_crud,
    equipment_fault_crud,
    history_record_crud,
    material_alert_crud,
    material_crud,
    order_crud,
    product_crud,
    production_line_crud,
    scenario_crud,
    task_crud,
    workshop_crud,
)
from app.plugin.module_schedule.model import (
    ScheduleAuditLog,
    ScheduleConfig,
    ScheduleEquipment,
    ScheduleEquipmentFault,
    ScheduleHistoryRecord,
    ScheduleMaterialAlert,
    ScheduleOrder,
    ScheduleScenario,
    ScheduleTask,
)


class DashboardService:
    """仪表盘服务"""

    @staticmethod
    async def get_stats(db: AsyncSession) -> dict[str, Any]:
        """获取统计数据"""
        pending_orders = await order_crud.get_pending(db)
        scheduled_orders = await order_crud.get_by_status(db, "scheduled")
        completed_orders = await order_crud.get_by_status(db, "completed")
        
        # 获取当前方案
        current_scenario = await scenario_crud.get_current(db)
        
        # 计算设备利用率
        equipments = await equipment_crud.get_active(db)
        total_load = sum(eq.capacity_per_hour for eq in equipments) if equipments else 1
        utilization = round(random.uniform(60, 85), 1)  # 模拟数据
        
        # 获取冲突数
        conflicts = 0
        if current_scenario:
            conflict_tasks = await task_crud.get_conflicts(db, current_scenario.id)
            conflicts = len(conflict_tasks)
        
        return {
            "pending": len(pending_orders),
            "scheduled": len(scheduled_orders),
            "completed": len(completed_orders),
            "utilization": utilization,
            "conflicts": conflicts,
            "material_alerts": 3,  # 模拟
        }

    @staticmethod
    async def get_recent_alerts(db: AsyncSession) -> list[dict[str, Any]]:
        """获取最近预警"""
        return [
            {
                "id": 1,
                "type": "conflict",
                "title": "任务时间冲突",
                "desc": "设备DY-001上任务ORD-2024001与ORD-2024002时间重叠",
                "time": "10分钟前",
            },
            {
                "id": 2,
                "type": "material",
                "title": "物料缺料预警",
                "desc": "订单ORD-2024003所需物料MAT-001库存不足",
                "time": "30分钟前",
            },
            {
                "id": 3,
                "type": "urgent",
                "title": "紧急订单提醒",
                "desc": "客户A级订单ORD-2024004即将超期",
                "time": "1小时前",
            },
        ]

    @staticmethod
    async def get_equipment_load(db: AsyncSession) -> list[dict[str, Any]]:
        """获取设备负荷分布"""
        return [
            {"name": "染色线-01", "load": 85},
            {"name": "染色线-02", "load": 72},
            {"name": "织造机-01", "load": 90},
            {"name": "织造机-02", "load": 65},
            {"name": "织造机-03", "load": 78},
        ]


class GanttService:
    """甘特图服务"""

    @staticmethod
    async def get_workshop_tree(db: AsyncSession) -> list[dict[str, Any]]:
        """获取车间设备树"""
        workshops = await workshop_crud.get_all(db)
        lines = await production_line_crud.get_all(db)
        equipments = await equipment_crud.get_active(db)
        
        tree = []
        for ws in workshops:
            ws_node = {
                "code": ws.code,
                "name": ws.name,
                "load": random.randint(60, 90),
                "expanded": True,
                "lines": [],
            }
            ws_lines = [l for l in lines if l.workshop_code == ws.code]
            for line in ws_lines:
                line_node = {
                    "code": line.code,
                    "name": line.name,
                    "expanded": True,
                    "equipments": [],
                }
                line_equipments = [e for e in equipments if e.line_code == line.code]
                for eq in line_equipments:
                    line_node["equipments"].append({
                        "code": eq.code,
                        "name": eq.name,
                        "type": eq.type,
                        "fixed_product": eq.fixed_product,
                        "load": random.randint(50, 95),
                        "fault": eq.is_fault,
                    })
                ws_node["lines"].append(line_node)
            tree.append(ws_node)
        return tree

    @staticmethod
    async def get_tasks(db: AsyncSession, scenario_id: int | None = None) -> list[dict[str, Any]]:
        """获取任务列表"""
        if not scenario_id:
            current = await scenario_crud.get_current(db)
            scenario_id = current.id if current else 1
            
        tasks = await task_crud.get_by_scenario(db, scenario_id)
        result = []
        for task in tasks:
            # 获取订单信息
            order = await db_get_by_id(db, ScheduleOrder, task.order_id)
            result.append({
                "id": task.id,
                "orderNo": task.order_no,
                "order_id": task.order_id,
                "equipment_code": task.equipment_code,
                "equipment_name": task.equipment_name,
                "process_type": task.process_type,
                "planned_start": task.planned_start.isoformat(),
                "planned_end": task.planned_end.isoformat(),
                "quantity": task.quantity,
                "priorityScore": task.priority_score,
                "conflict": task.conflict,
                "conflict_reason": task.conflict_reason,
                "violation": task.violation,
                "violation_reason": task.violation_reason,
                "left": 0,  # 前端计算
                "width": 100,  # 前端计算
                "product": order.product_name if order else "",
                "customer": order.customer_name if order else "",
            })
        return result

    @staticmethod
    async def check_conflicts(db: AsyncSession, scenario_id: int) -> list[dict[str, Any]]:
        """检查冲突"""
        tasks = await task_crud.get_by_scenario(db, scenario_id)
        conflicts = []
        
        # 简单的冲突检测逻辑
        for i, task1 in enumerate(tasks):
            for task2 in tasks[i+1:]:
                if (task1.equipment_code == task2.equipment_code and
                    task1.planned_start < task2.planned_end and
                    task1.planned_end > task2.planned_start):
                    conflicts.append({
                        "task1_id": task1.id,
                        "task2_id": task2.id,
                        "equipment": task1.equipment_code,
                        "reason": f"时间重叠: {task1.order_no} 与 {task2.order_no}",
                    })
        return conflicts


class OrderService:
    """订单服务"""

    @staticmethod
    async def get_pending_orders(db: AsyncSession) -> list[dict[str, Any]]:
        """获取待排订单"""
        orders = await order_crud.get_pending(db)
        return [
            {
                "id": o.id,
                "no": o.order_no,
                "customer": o.customer_name,
                "level": o.customer_level,
                "product": o.product_name,
                "qty": o.quantity,
                "deliveryDate": o.delivery_date.strftime("%Y-%m-%d") if isinstance(o.delivery_date, datetime) else str(o.delivery_date)[:10],
                "priorityScore": o.priority_score,
                "materialReady": o.material_ready,
                "selected": False,
            }
            for o in orders
        ]

    @staticmethod
    async def calculate_priority(order: ScheduleOrder, params: dict[str, Any]) -> float:
        """计算订单优先级"""
        # 交期紧迫度 (距离交货日期的天数)
        days_to_delivery = (order.delivery_date - datetime.now()).days
        date_score = max(0, min(100, (30 - days_to_delivery) / 30 * 100))
        
        # 客户等级
        level_scores = {"A": 100, "B": 70, "C": 40}
        customer_score = level_scores.get(order.customer_level, 40)
        
        # 订单金额 (归一化到0-100)
        amount_score = min(100, order.amount / 10000 * 100)
        
        # 付款风险 (模拟)
        payment_score = random.uniform(60, 95)
        
        # 物料齐套度
        material_score = 100 if order.material_ready else 30
        
        # 加权计算
        total = (
            params.get("date_weight", 30) * date_score / 100 +
            params.get("customer_weight", 25) * customer_score / 100 +
            params.get("amount_weight", 20) * amount_score / 100 +
            params.get("payment_weight", 15) * payment_score / 100 +
            params.get("material_weight", 10) * material_score / 100
        )
        return round(total, 2)


class TaskService:
    """任务服务"""

    @staticmethod
    async def adjust_task(
        db: AsyncSession, task_id: int, new_start: datetime, new_end: datetime, 
        reason: str, user_id: int, user_name: str
    ) -> dict[str, Any]:
        """调整任务时间"""
        task = await db_get_by_id(db, ScheduleTask, task_id)
        if not task:
            raise ValueError("任务不存在")
            
        old_value = f"{task.planned_start} ~ {task.planned_end}"
        
        # 更新任务
        await db_update(db, ScheduleTask, task_id, {
            "planned_start": new_start,
            "planned_end": new_end,
        })
        
        # 记录审计日志
        await db_create(db, ScheduleAuditLog, {
            "task_id": task_id,
            "order_no": task.order_no,
            "operation_type": "adjust_time",
            "operation_desc": f"调整任务时间: {reason}",
            "old_value": old_value,
            "new_value": f"{new_start} ~ {new_end}",
            "user_id": user_id,
            "user_name": user_name,
            "is_violation": False,
        })
        
        return {"success": True}

    @staticmethod
    async def move_task(
        db: AsyncSession, task_id: int, new_equipment_code: str,
        reason: str, user_id: int, user_name: str
    ) -> dict[str, Any]:
        """移动任务到另一设备"""
        task = await db_get_by_id(db, ScheduleTask, task_id)
        if not task:
            raise ValueError("任务不存在")
            
        old_equipment = task.equipment_code
        
        # 检查是否违反固定匹配规则
        equipment = await equipment_crud.get_by_code(db, new_equipment_code)
        is_violation = False
        violation_reason = None
        
        if equipment and equipment.fixed_product:
            order = await db_get_by_id(db, ScheduleOrder, task.order_id)
            if order and order.product_code != equipment.fixed_product:
                is_violation = True
                violation_reason = f"设备 {new_equipment_code} 固定产品为 {equipment.fixed_product}"
        
        # 更新任务
        await db_update(db, ScheduleTask, task_id, {
            "equipment_code": new_equipment_code,
            "equipment_name": equipment.name if equipment else new_equipment_code,
            "violation": is_violation,
            "violation_reason": violation_reason,
        })
        
        # 记录审计日志
        await db_create(db, ScheduleAuditLog, {
            "task_id": task_id,
            "order_no": task.order_no,
            "operation_type": "move_equipment",
            "operation_desc": f"更换设备: {reason}",
            "old_value": old_equipment,
            "new_value": new_equipment_code,
            "user_id": user_id,
            "user_name": user_name,
            "is_violation": is_violation,
        })
        
        return {"success": True, "is_violation": is_violation}


class ScenarioService:
    """方案服务"""

    @staticmethod
    async def get_all_scenarios(db: AsyncSession) -> list[dict[str, Any]]:
        """获取所有方案"""
        scenarios = await scenario_crud.get_all(db)
        return [
            {
                "id": s.id,
                "name": s.name,
                "description": s.description,
                "is_current": s.is_current,
                "created_time": s.created_time.isoformat(),
            }
            for s in scenarios
        ]

    @staticmethod
    async def compare_scenarios(db: AsyncSession, scenario_ids: list[int]) -> list[dict[str, Any]]:
        """对比方案"""
        result = []
        for sid in scenario_ids:
            scenario = await db_get_by_id(db, ScheduleScenario, sid)
            if scenario:
                tasks = await task_crud.get_by_scenario(db, sid)
                conflicts = await task_crud.get_conflicts(db, sid)
                result.append({
                    "id": scenario.id,
                    "name": scenario.name,
                    "on_time_rate": round(random.uniform(85, 98), 1),
                    "utilization": round(random.uniform(70, 90), 1),
                    "conflict_count": len(conflicts),
                    "total_tasks": len(tasks),
                })
        return result


class ScheduleExecuteService:
    """排程执行服务"""

    @staticmethod
    async def execute(
        db: AsyncSession, order_ids: list[int], params: dict[str, Any]
    ) -> dict[str, Any]:
        """执行排程"""
        scheduled = 0
        material_issues = 0
        
        for order_id in order_ids:
            order = await db_get_by_id(db, ScheduleOrder, order_id)
            if not order:
                continue
                
            # 检查物料
            if not order.material_ready:
                material_issues += 1
                
            # 计算优先级
            priority = await OrderService.calculate_priority(order, params)
            # 更新优先级并将订单状态改为已排程
            await db_update(db, ScheduleOrder, order_id, {
                "priority_score": priority,
                "status": "scheduled",
            })
            
            # 创建任务 (简化逻辑)
            scheduled += 1
        
        return {
            "scheduled": scheduled,
            "material_issues": material_issues,
            "on_time_rate": round(random.uniform(85, 95), 1),
            "utilization": round(random.uniform(75, 88), 1),
        }


class RushOrderService:
    """紧急插单服务"""

    @staticmethod
    async def analyze_impact(
        db: AsyncSession, rush_order: dict[str, Any]
    ) -> dict[str, Any]:
        """分析插单影响"""
        # 模拟分析结果（原型图字段名）
        return {
            "impactOrders": [
                {"id": 1, "no": "ORD-2024005", "delayDays": 1},
                {"id": 2, "no": "ORD-2024006", "delayDays": 2},
            ],
            "suggestTime": "2024-03-15 08:00",
            "totalDelay": 3,
            "suggestEquipment": "DY-002",
        }

    @staticmethod
    async def confirm_rush(
        db: AsyncSession, rush_order: dict[str, Any], user_id: int
    ) -> dict[str, Any]:
        """确认插单"""
        # 前端字段: order_no/product_code/quantity/delivery_date
        delivery_date_str = rush_order.get("delivery_date", "")
        if delivery_date_str:
            try:
                delivery_date = datetime.strptime(str(delivery_date_str)[:10], "%Y-%m-%d")
            except Exception:
                delivery_date = datetime.now() + timedelta(days=7)
        else:
            delivery_date = datetime.now() + timedelta(days=7)

        product_code = rush_order.get("product_code", "RUSH")
        new_order = await db_create(db, ScheduleOrder, {
            "order_no": rush_order.get("order_no", f"RUSH-{datetime.now().strftime('%Y%m%d%H%M%S')}"),
            "customer_code": "RUSH",
            "customer_name": "紧急客户",
            "customer_level": rush_order.get("level", "A"),
            "product_code": product_code,
            "product_name": product_code,
            "quantity": rush_order.get("quantity", 1),
            "delivery_date": delivery_date,
            "process_type": rush_order.get("process", "dyeing"),
            "priority_score": 95.0,
            "material_ready": False,
            "amount": 0.0,
            "status": "pending",
        })
        
        return {"success": True, "order_id": new_order.id}


class MaterialService:
    """物料服务"""

    @staticmethod
    async def get_alerts(db: AsyncSession) -> list[dict[str, Any]]:
        """获取物料预警"""
        alerts = await material_alert_crud.get_all(db)
        return [
            {
                "id": a.id,
                "orderNo": a.order_no,
                "product": a.product_code,
                "material": a.material_name,
                "required": a.required_qty,
                "available": a.available_qty,
                "gap": a.gap_qty,
                "etaDate": a.eta_date.strftime("%Y-%m-%d") if a.eta_date else None,
            }
            for a in alerts
        ]

    @staticmethod
    async def get_forecast(db: AsyncSession) -> list[dict[str, Any]]:
        """获取物料需求展望"""
        materials = await material_crud.get_all(db)
        result = []
        for m in materials:
            shortage = max(0.0, m.safety_stock - m.current_stock - m.in_transit)
            result.append({
                "material": m.name,
                "code": m.code,
                "current_stock": m.current_stock,
                "safety_stock": m.safety_stock,
                "in_transit": m.in_transit,
                "shortage": shortage,
                "etaDate": m.eta_date.strftime("%Y-%m-%d") if m.eta_date else None,
            })
        return result


class HistoryService:
    """历史服务"""

    @staticmethod
    async def search(
        db: AsyncSession, product: str | None, scale: str | None, type: str | None
    ) -> list[dict[str, Any]]:
        """搜索历史记录"""
        records = await history_record_crud.search_similar(db, product, scale, type)
        return [
            {
                "id": r.id,
                "scenario_id": r.scenario_id,
                "product_code": r.product_code,
                "product_name": r.product_name,
                "order_scale": r.order_scale,
                "scenario_type": r.scenario_type,
                "solution": r.solution,
                "result": r.result,
                "success": r.success,
                "tags": r.tags.split(",") if r.tags else [],
                "similarity": round(random.uniform(70, 95), 1),
                "date": "2024-01-15",
            }
            for r in records
        ]


class AuditService:
    """审计服务"""

    @staticmethod
    async def get_logs(
        db: AsyncSession, task_id: int | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        """获取审计日志"""
        if task_id:
            logs = await audit_log_crud.get_by_task(db, task_id)
        else:
            # 获取最近日志
            from sqlalchemy import select
            from app.plugin.module_schedule.model import ScheduleAuditLog
            result = await db.execute(
                select(ScheduleAuditLog)
                .where(ScheduleAuditLog.status == "0")
                .order_by(desc(ScheduleAuditLog.created_time))
                .limit(limit)
            )
            logs = list(result.scalars().all())
            
        # 操作类型映射（原型图样式）
        type_map = {
            "adjust_time": ("adjust", "时间调整"),
            "move_equipment": ("equipment", "设备变更"),
            "violation": ("violation", "违规授权"),
            "fault": ("fault", "故障申报"),
        }
        return [
            {
                "id": log.id,
                "task_id": log.task_id,
                "order_no": log.order_no,
                "operation_type": log.operation_type,
                "operation_desc": log.operation_desc,
                "old_value": log.old_value,
                "new_value": log.new_value,
                "user_name": log.user_name,
                "is_violation": log.is_violation,
                "created_time": log.created_time.isoformat() if log.created_time else "",
                # 原型图额外字段
                "type": type_map.get(log.operation_type, ("adjust", "操作"))[0],
                "typeText": type_map.get(log.operation_type, ("adjust", "操作"))[1],
                "title": f"{type_map.get(log.operation_type, ('adjust','操作'))[1]}: {log.order_no or ''}",
                "detail": log.operation_desc or "",
                "operator": log.user_name or "",
                "reason": log.operation_desc or "",
                "authorizedBy": log.user_name if log.is_violation else None,
                "time": log.created_time.strftime("%Y-%m-%d %H:%M") if log.created_time else "",
            }
            for log in logs
        ]


class FaultService:
    """故障服务"""

    @staticmethod
    async def get_active_faults(db: AsyncSession) -> list[dict[str, Any]]:
        """获取活跃故障"""
        faults = await equipment_fault_crud.get_active(db)
        return [
            {
                "id": f.id,
                "equipment_code": f.equipment_code,
                "start_time": f.start_time.isoformat(),
                "reason": f.reason,
            }
            for f in faults
        ]

    @staticmethod
    async def report_fault(
        db: AsyncSession, equipment_code: str, start_time: datetime, 
        end_time: datetime | None, reason: str | None
    ) -> dict[str, Any]:
        """报告故障"""
        fault = await db_create(db, ScheduleEquipmentFault, {
            "equipment_code": equipment_code,
            "start_time": start_time,
            "end_time": end_time,
            "reason": reason,
            "is_resolved": False,
        })
        
        # 更新设备状态
        equipment = await equipment_crud.get_by_code(db, equipment_code)
        if equipment:
            await db_update(db, ScheduleEquipment, equipment.id, {"is_fault": True})
            
        return {"success": True, "fault_id": fault.id}


class MasterDataService:
    """主数据服务"""

    @staticmethod
    async def get_orders(db: AsyncSession) -> list[dict[str, Any]]:
        """获取所有订单"""
        orders = await order_crud.get_all(db)
        return [
            {
                "id": o.id,
                "no": o.order_no,
                "customer": o.customer_name,
                "product": o.product_name,
                "qty": o.quantity,
                "deliveryDate": o.delivery_date.strftime("%Y-%m-%d") if isinstance(o.delivery_date, datetime) else str(o.delivery_date)[:10],
                "status": "已排程" if o.status == "scheduled" else "待排",
            }
            for o in orders
        ]

    @staticmethod
    async def get_equipments(db: AsyncSession) -> list[dict[str, Any]]:
        """获取所有设备"""
        equipments = await equipment_crud.get_all(db)
        workshops = await workshop_crud.get_all(db)
        lines = await production_line_crud.get_all(db)
        
        ws_map = {w.code: w.name for w in workshops}
        line_map = {l.code: l for l in lines}
        
        return [
            {
                "code": e.code,
                "name": e.name,
                "type": e.type,
                "workshop": ws_map.get(line_map.get(e.line_code, type('obj', (object,), {'workshop_code': ''})()).workshop_code, ""),
                "fixedProduct": e.fixed_product,
                "status": "正常" if not e.is_fault else "故障",
            }
            for e in equipments
        ]

    @staticmethod
    async def get_materials(db: AsyncSession) -> list[dict[str, Any]]:
        """获取所有物料"""
        materials = await material_crud.get_all(db)
        return [
            {
                "code": m.code,
                "name": m.name,
                "current": m.current_stock,
                "safety": m.safety_stock,
                "inTransit": m.in_transit,
                "etaDate": m.eta_date.strftime("%Y-%m-%d") if m.eta_date else None,
            }
            for m in materials
        ]


class ConfigService:
    """配置服务"""

    @staticmethod
    async def get_all_configs(db: AsyncSession) -> list[dict[str, Any]]:
        """获取所有配置"""
        configs = await config_crud.get_all(db)
        return [
            {
                "id": c.id,
                "config_key": c.config_key,
                "config_value": c.config_value,
                "config_type": c.config_type,
                "description": c.description,
            }
            for c in configs
        ]

    @staticmethod
    async def update_config(db: AsyncSession, key: str, value: str) -> dict[str, Any]:
        """更新配置"""
        config = await config_crud.get_by_key(db, key)
        if config:
            await db_update(db, ScheduleConfig, config.id, {"config_value": value})
        return {"success": True}
