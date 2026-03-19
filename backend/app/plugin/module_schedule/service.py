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
        
        # 获取物料预警数量（真实数据）
        material_alerts = await material_alert_crud.get_all(db)
        
        return {
            "pending": len(pending_orders),
            "scheduled": len(scheduled_orders),
            "completed": len(completed_orders),
            "utilization": utilization,
            "conflicts": conflicts,
            "material_alerts": len(material_alerts),
        }

    @staticmethod
    async def get_recent_alerts(db: AsyncSession) -> list[dict[str, Any]]:
        """获取最近预警（从数据库查询真实数据）"""
        alerts = []
        
        # 1. 获取物料缺料预警
        material_alerts = await material_alert_crud.get_all(db)
        for alert in material_alerts[:3]:  # 最多取3条
            alerts.append({
                "id": f"mat_{alert.id}",
                "type": "material",
                "title": f"物料缺料预警",
                "desc": f"订单{alert.order_no}所需物料{alert.material_name}缺口{alert.gap_qty}",
                "time": "刚刚",
            })
        
        # 2. 获取任务冲突预警
        current_scenario = await scenario_crud.get_current(db)
        if current_scenario:
            conflict_tasks = await task_crud.get_conflicts(db, current_scenario.id)
            for task in conflict_tasks[:2]:  # 最多取2条
                alerts.append({
                    "id": f"conflict_{task.id}",
                    "type": "conflict",
                    "title": "任务时间冲突",
                    "desc": f"设备{task.equipment_code}上任务{task.order_no}存在冲突",
                    "time": "刚刚",
                })
        
        # 3. 获取设备故障预警
        fault_equipments = await equipment_fault_crud.get_active_faults(db)
        for fault in fault_equipments[:2]:  # 最多取2条
            alerts.append({
                "id": f"fault_{fault.id}",
                "type": "fault",
                "title": "设备故障预警",
                "desc": f"设备{fault.equipment_code}故障: {fault.reason or '未知故障'}",
                "time": "刚刚",
            })
        
        # 4. 获取即将超期的紧急订单
        urgent_orders = await order_crud.get_urgent_orders(db)
        for order in urgent_orders[:2]:  # 最多取2条
            alerts.append({
                "id": f"urgent_{order.id}",
                "type": "urgent",
                "title": "紧急订单提醒",
                "desc": f"客户{order.customer_level}级订单{order.order_no}即将超期",
                "time": "刚刚",
            })
        
        return alerts[:6]  # 最多返回6条

    @staticmethod
    async def get_equipment_load(db: AsyncSession) -> list[dict[str, Any]]:
        """获取设备负荷分布（根据真实任务计算）"""
        # 获取当前方案
        current_scenario = await scenario_crud.get_current(db)
        scenario_id = current_scenario.id if current_scenario else None
        
        # 获取所有设备
        equipments = await equipment_crud.get_active(db)
        
        # 获取当前方案下的所有任务
        tasks = []
        if scenario_id:
            tasks = await task_crud.get_by_scenario(db, scenario_id)
        
        # 计算每个设备的负荷
        result = []
        for eq in equipments:
            # 计算该设备上的任务数量占总任务的比例作为负荷
            eq_tasks = [t for t in tasks if t.equipment_code == eq.code]
            if tasks:
                load = min(100, round(len(eq_tasks) / max(1, len(tasks)) * 100 * len(equipments)))
            else:
                load = 0
            
            # 如果有故障，标记为100%负荷或特殊状态
            if eq.is_fault:
                load = 100
            
            result.append({
                "name": eq.name,
                "load": load,
            })
        
        return result if result else [{"name": "暂无设备", "load": 0}]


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
    async def check_conflicts(db: AsyncSession, scenario_id: int | None) -> list[dict[str, Any]]:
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
        
        try:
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
        except Exception as e:
            await db.rollback()
            raise ValueError(f"调整任务时间失败: {e!s}")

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
        equipment_name = new_equipment_code  # 默认使用设备编码
        
        if equipment:
            equipment_name = equipment.name
            if equipment.fixed_product:
                order = await db_get_by_id(db, ScheduleOrder, task.order_id)
                if order and order.product_code != equipment.fixed_product:
                    is_violation = True
                    violation_reason = f"设备 {new_equipment_code} 固定产品为 {equipment.fixed_product}"
        
        try:
            # 更新任务
            await db_update(db, ScheduleTask, task_id, {
                "equipment_code": new_equipment_code,
                "equipment_name": equipment_name,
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
        except Exception as e:
            await db.rollback()
            raise ValueError(f"移动任务失败: {e!s}")


class ScenarioService:
    """方案服务"""

    @staticmethod
    async def get_all_scenarios(db: AsyncSession) -> list[dict[str, Any]]:
        """获取所有方案"""
        import json
        scenarios = await scenario_crud.get_all(db)
        result = []
        for s in scenarios:
            # 解析 params_json
            params = None
            if s.params_json:
                try:
                    params = json.loads(s.params_json)
                except (json.JSONDecodeError, TypeError):
                    params = None
            result.append({
                "id": s.id,
                "name": s.name,
                "description": s.description,
                "is_current": s.is_current,
                "params": params,
                "created_time": s.created_time.isoformat(),
            })
        return result

    @staticmethod
    async def create_scenario(
        db: AsyncSession, name: str, description: str | None = None, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """创建方案"""
        import json
        scenario_data = {
            "name": name,
            "description": description or "",
            "params_json": json.dumps(params) if params else None,
            "is_active": True,
            "is_current": False,
        }
        scenario = await db_create(db, ScheduleScenario, scenario_data)
        return {
            "id": scenario.id,
            "name": scenario.name,
            "description": scenario.description,
            "is_current": scenario.is_current,
            "created_time": scenario.created_time.isoformat(),
        }

    @staticmethod
    async def update_scenario(
        db: AsyncSession, scenario_id: int, name: str | None = None, 
        description: str | None = None, is_current: bool | None = None,
        params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """修改方案"""
        import json
        scenario = await db_get_by_id(db, ScheduleScenario, scenario_id)
        if not scenario:
            return {"success": False, "message": "方案不存在"}
        
        update_data = {}
        if name is not None:
            update_data["name"] = name
        if description is not None:
            update_data["description"] = description
        if is_current is not None:
            update_data["is_current"] = is_current
            # 如果设为当前方案，取消其他方案的当前状态
            if is_current:
                await scenario_crud.clear_current(db)
        if params is not None:
            update_data["params_json"] = json.dumps(params)
        
        if update_data:
            await db_update(db, ScheduleScenario, scenario_id, update_data)
        
        return {"success": True, "message": "修改成功"}

    @staticmethod
    async def delete_scenario(db: AsyncSession, scenario_id: int) -> dict[str, Any]:
        """删除方案（软删除）"""
        scenario = await db_get_by_id(db, ScheduleScenario, scenario_id)
        if not scenario:
            return {"success": False, "message": "方案不存在"}
        
        if scenario.is_current:
            return {"success": False, "message": "当前方案不能删除"}
        
        await db_update(db, ScheduleScenario, scenario_id, {"status": "1"})  # 软删除
        return {"success": True, "message": "删除成功"}

    @staticmethod
    async def compare_scenarios(db: AsyncSession, scenario_ids: list[int]) -> list[dict[str, Any]]:
        """对比方案 - 根据真实数据计算评估指标"""
        result = []
        for sid in scenario_ids:
            scenario = await db_get_by_id(db, ScheduleScenario, sid)
            if not scenario:
                continue
                
            tasks = await task_crud.get_by_scenario(db, sid)
            conflicts = await task_crud.get_conflicts(db, sid)
            
            if not tasks:
                result.append({
                    "id": scenario.id,
                    "name": scenario.name,
                    "on_time_rate": 0.0,
                    "utilization": 0.0,
                    "avg_delay_days": 0.0,
                    "material_ready_rate": 0.0,
                    "process_link_score": 0.0,
                    "conflict_count": 0,
                    "total_tasks": 0,
                })
                continue
            
            # 1. 整体交期达成率 = 按时完成订单数 / 总订单数
            on_time_tasks = [t for t in tasks if t.planned_end and t.order_id]
            on_time_count = 0
            for task in on_time_tasks:
                order = await db_get_by_id(db, ScheduleOrder, task.order_id)
                if order and order.delivery_date and task.planned_end <= order.delivery_date:
                    on_time_count += 1
            on_time_rate = (on_time_count / len(on_time_tasks) * 100) if on_time_tasks else 0.0
            
            # 2. 设备利用率 = 任务总时长 / 设备可用总时长
            # 计算排程时间范围（取所有任务的最早开始和最晚结束）
            if tasks:
                min_start = min(t.planned_start for t in tasks if t.planned_start)
                max_end = max(t.planned_end for t in tasks if t.planned_end)
                schedule_duration_hours = (max_end - min_start).total_seconds() / 3600 if min_start and max_end else 1
                
                # 获取使用的设备
                used_equipment_codes = set(t.equipment_code for t in tasks if t.equipment_code)
                equipments = await equipment_crud.get_active(db)
                used_equipments = [eq for eq in equipments if eq.code in used_equipment_codes]
                
                # 计算总可用时长 = 设备数量 × 排程时长
                total_available_hours = len(used_equipments) * schedule_duration_hours if used_equipments else 1
                
                # 计算任务总时长
                total_task_hours = sum(
                    (t.planned_end - t.planned_start).total_seconds() / 3600
                    for t in tasks if t.planned_start and t.planned_end
                )
                
                utilization = min(100.0, (total_task_hours / total_available_hours * 100)) if total_available_hours > 0 else 0.0
            else:
                utilization = 0.0
            
            # 3. 平均延期天数 = SUM(延期天数) / 延期订单数
            delay_days_list = []
            for task in tasks:
                if task.order_id:
                    order = await db_get_by_id(db, ScheduleOrder, task.order_id)
                    if order and order.delivery_date and task.planned_end and task.planned_end > order.delivery_date:
                        delay = (task.planned_end - order.delivery_date).days
                        if delay > 0:
                            delay_days_list.append(delay)
            avg_delay_days = sum(delay_days_list) / len(delay_days_list) if delay_days_list else 0.0
            
            # 4. 物料齐套率 = 齐套订单数 / 总订单数
            material_ready_count = 0
            checked_orders = set()
            for task in tasks:
                if task.order_id and task.order_id not in checked_orders:
                    checked_orders.add(task.order_id)
                    order = await db_get_by_id(db, ScheduleOrder, task.order_id)
                    if order and order.material_ready:
                        material_ready_count += 1
            total_orders = len(checked_orders)
            material_ready_rate = (material_ready_count / total_orders * 100) if total_orders > 0 else 0.0
            
            # 5. 染色-织造衔接度 = 基于两工序时间衔接紧密程度计算
            # 查找有染色和织造两道工序的订单
            link_scores = []
            order_tasks_map: dict[int, list] = {}
            for task in tasks:
                if task.order_id:
                    if task.order_id not in order_tasks_map:
                        order_tasks_map[task.order_id] = []
                    order_tasks_map[task.order_id].append(task)
            
            for order_id, order_tasks in order_tasks_map.items():
                dyeing_task = next((t for t in order_tasks if t.process_type == "dyeing"), None)
                weaving_task = next((t for t in order_tasks if t.process_type == "weaving"), None)
                
                if dyeing_task and weaving_task and dyeing_task.planned_end and weaving_task.planned_start:
                    # 计算等待时长（小时）
                    wait_hours = (weaving_task.planned_start - dyeing_task.planned_end).total_seconds() / 3600
                    # 理想衔接时间为2小时，超过则扣分
                    ideal_link_hours = 2
                    if wait_hours <= ideal_link_hours:
                        link_scores.append(100)  # 完美衔接
                    elif wait_hours <= 8:
                        link_scores.append(80)   # 较好衔接
                    elif wait_hours <= 24:
                        link_scores.append(60)   # 一般衔接
                    else:
                        link_scores.append(max(0, 100 - (wait_hours - 24) * 2))  # 较差衔接
            
            process_link_score = sum(link_scores) / len(link_scores) if link_scores else 100.0
            
            result.append({
                "id": scenario.id,
                "name": scenario.name,
                "on_time_rate": round(on_time_rate, 1),
                "utilization": round(utilization, 1),
                "avg_delay_days": round(avg_delay_days, 1),
                "material_ready_rate": round(material_ready_rate, 1),
                "process_link_score": round(process_link_score, 1),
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
        """执行排程（一键排程流程）
        
        流程：
        1. 加载数据（订单、设备、物料、工艺）
        2. 计算优先级并排序
        3. 依次分配设备（遵守固定匹配规则）
        4. 校验物料约束，标记缺料订单
        5. 优化染色-织造工序衔接
        6. 生成甘特图排程结果
        """
        # 获取排程时间范围（默认未来60天）
        schedule_start = datetime.now()
        schedule_end = schedule_start + timedelta(days=params.get("schedule_days", 60))
        
        # 1. 加载基础数据
        orders = []
        for order_id in order_ids:
            order = await db_get_by_id(db, ScheduleOrder, order_id)
            if order and order.status in ["pending", "scheduled"]:
                orders.append(order)
        
        if not orders:
            return {
                "scheduled": 0,
                "material_issues": 0,
                "on_time_rate": 0,
                "utilization": 0,
                "message": "没有可排程的订单",
            }
        
        # 获取所有设备
        equipments = await equipment_crud.get_active(db)
        # 按工序类型分组设备
        equipment_by_type: dict[str, list[ScheduleEquipment]] = {}
        for eq in equipments:
            if eq.type not in equipment_by_type:
                equipment_by_type[eq.type] = []
            equipment_by_type[eq.type].append(eq)
        
        # 获取当前激活方案
        current_scenario = await scenario_crud.get_current(db)
        if not current_scenario:
            # 创建新方案
            current_scenario = await db_create(db, ScheduleScenario, {
                "name": f"自动排程-{schedule_start.strftime('%Y%m%d%H%M')}",
                "description": "一键排程自动生成",
                "is_current": True,
                "created_time": schedule_start,
            })
        
        # 2. 计算优先级并排序
        order_priorities = []
        for order in orders:
            priority = await OrderService.calculate_priority(order, params)
            order_priorities.append((order, priority))
            # 更新优先级
            await db_update(db, ScheduleOrder, order.id, {"priority_score": priority})
        
        # 按优先级降序排序
        order_priorities.sort(key=lambda x: x[1], reverse=True)
        
        # 3. 依次分配设备
        scheduled = 0
        material_issues = 0
        conflict_count = 0
        
        # 设备时间槽记录：{equipment_code: [(start, end, task_id), ...]}
        equipment_slots: dict[str, list[tuple[datetime, datetime, int]]] = {
            eq.code: [] for eq in equipments
        }
        
        # 加载现有任务占用的时间槽
        existing_tasks = await task_crud.get_by_scenario(db, current_scenario.id)
        for task in existing_tasks:
            if task.equipment_code in equipment_slots:
                equipment_slots[task.equipment_code].append(
                    (task.planned_start, task.planned_end, task.id)
                )
        
        for order, priority in order_priorities:
            # 4. 校验物料约束
            if not order.material_ready:
                material_issues += 1
                # 标记缺料但仍尝试排程（可配置为跳过）
                if params.get("skip_no_material", False):
                    continue
            
            # 获取工序类型对应的设备
            process_type = order.process_type or "dyeing"
            available_equipments = equipment_by_type.get(process_type, [])
            
            if not available_equipments:
                continue
            
            # 选择最优设备（遵守固定匹配规则）
            best_equipment = None
            best_start_time = None
            min_end_time = schedule_end
            
            for equipment in available_equipments:
                # 检查固定匹配规则
                if equipment.fixed_product and equipment.fixed_product != order.product_code:
                    # 固定产品不匹配，跳过或标记违规
                    if params.get("strict_fixed_match", True):
                        continue  # 严格遵守固定匹配
                
                # 计算加工时长
                capacity = equipment.capacity_per_hour or 100.0
                process_hours = order.quantity / capacity
                process_duration = timedelta(hours=max(process_hours, 1))
                
                # 找最早可用时间槽
                slots = equipment_slots.get(equipment.code, [])
                slots.sort(key=lambda x: x[0])
                
                # 尝试找到合适的时间段
                potential_start = schedule_start
                potential_end = potential_start + process_duration
                
                # 检查与现有任务的冲突
                for slot_start, slot_end, _ in slots:
                    if potential_start < slot_end and potential_end > slot_start:
                        # 有冲突，移到该任务之后
                        potential_start = slot_end
                        potential_end = potential_start + process_duration
                
                # 检查是否在排程范围内
                if potential_end <= schedule_end and potential_end < min_end_time:
                    best_equipment = equipment
                    best_start_time = potential_start
                    min_end_time = potential_end
            
            if not best_equipment or not best_start_time:
                continue  # 无法找到合适设备或时间段
            
            # 计算加工时长
            capacity = best_equipment.capacity_per_hour or 100.0
            process_hours = order.quantity / capacity
            process_duration = timedelta(hours=max(process_hours, 1))
            planned_end = best_start_time + process_duration
            
            # 5. 优化染色-织造工序衔接（简化版）
            # 如果是织造工序，检查是否有前置染色任务
            if process_type == "weaving":
                # 查找同一订单的染色任务
                dyeing_tasks = [
                    t for t in existing_tasks 
                    if t.order_id == order.id and t.process_type == "dyeing"
                ]
                if dyeing_tasks:
                    # 确保织造在染色之后，并预留衔接时间（默认2小时）
                    link_time = timedelta(hours=params.get("process_link_hours", 2))
                    min_weaving_start = dyeing_tasks[0].planned_end + link_time
                    if best_start_time < min_weaving_start:
                        best_start_time = min_weaving_start
                        planned_end = best_start_time + process_duration
            
            # 检查冲突
            has_conflict = False
            conflict_reason = None
            for slot_start, slot_end, _ in equipment_slots.get(best_equipment.code, []):
                if best_start_time < slot_end and planned_end > slot_start:
                    has_conflict = True
                    conflict_reason = f"与设备 {best_equipment.code} 上其他任务时间重叠"
                    conflict_count += 1
                    break
            
            # 创建任务
            task = await db_create(db, ScheduleTask, {
                "scenario_id": current_scenario.id,
                "order_id": order.id,
                "order_no": order.order_no,
                "equipment_code": best_equipment.code,
                "equipment_name": best_equipment.name,
                "process_type": process_type,
                "planned_start": best_start_time,
                "planned_end": planned_end,
                "quantity": order.quantity,
                "priority_score": priority,
                "status": "planned",
                "conflict": has_conflict,
                "conflict_reason": conflict_reason,
                "violation": bool(best_equipment.fixed_product and best_equipment.fixed_product != order.product_code),
                "violation_reason": f"设备固定产品为 {best_equipment.fixed_product}" if (best_equipment.fixed_product and best_equipment.fixed_product != order.product_code) else None,
            })
            
            # 更新设备时间槽
            equipment_slots[best_equipment.code].append((best_start_time, planned_end, task.id))
            
            # 更新订单状态
            await db_update(db, ScheduleOrder, order.id, {
                "status": "scheduled",
                "scheduled_date": schedule_start,
            })
            
            scheduled += 1
        
        # 6. 计算排程结果指标
        total_tasks = len(equipment_slots)
        occupied_slots = sum(1 for slots in equipment_slots.values() if slots)
        
        # 计算设备利用率
        utilization = 0.0
        if equipments:
            total_capacity = sum(
                (schedule_end - schedule_start).total_seconds() / 3600 * eq.capacity_per_hour
                for eq in equipments
            )
            used_capacity = sum(
                sum((end - start).total_seconds() / 3600 for start, end, _ in slots)
                for slots in equipment_slots.values()
            )
            utilization = round(used_capacity / total_capacity * 100, 1) if total_capacity > 0 else 0
        
        # 计算准时率（基于交付日期）
        on_time_count = 0
        for order, _ in order_priorities:
            # 获取该订单的所有任务
            order_task_list = await task_crud.get_by_order(db, order.id)
            order_tasks = [
                t for t in existing_tasks + order_task_list
                if t and t.order_id == order.id
            ]
            if order_tasks:
                latest_end = max(t.planned_end for t in order_tasks if t.planned_end)
                if latest_end <= order.delivery_date:
                    on_time_count += 1
        
        total_scheduled = len([o for o, _ in order_priorities])
        on_time_rate = round(on_time_count / total_scheduled * 100, 1) if total_scheduled > 0 else 0
        
        return {
            "scheduled": scheduled,
            "material_issues": material_issues,
            "conflicts": conflict_count,
            "on_time_rate": on_time_rate,
            "utilization": utilization,
            "scenario_id": current_scenario.id,
            "scenario_name": current_scenario.name,
        }

    @staticmethod
    async def reschedule_partial(
        db: AsyncSession, 
        modified_order_ids: list[int],
        params: dict[str, Any],
        user_id: int,
        user_name: str
    ) -> dict[str, Any]:
        """局部重排流程
        
        流程：
        1. 接收新增/删除/修改的订单信息
        2. 识别受影响的已排程订单
        3. 释放相关设备时段资源
        4. 重新计算受影响订单的排程位置
        5. 生成调整建议，计算影响分析
        6. 等待人工确认后执行
        """
        # 获取当前方案
        current_scenario = await scenario_crud.get_current(db)
        if not current_scenario:
            return {
                "success": False,
                "message": "未找到当前激活的排程方案",
                "impact_analysis": None,
            }
        
        # 1-2. 识别受影响的订单
        affected_orders = set()
        released_slots: dict[str, list[tuple[datetime, datetime]]] = {}
        
        for order_id in modified_order_ids:
            order = await db_get_by_id(db, ScheduleOrder, order_id)
            if not order:
                continue
            
            affected_orders.add(order_id)
            
            # 获取该订单的所有任务
            order_tasks = await task_crud.get_by_order(db, order_id)
            for task in order_tasks:
                if task.scenario_id == current_scenario.id:
                    # 3. 释放设备时段资源
                    if task.equipment_code not in released_slots:
                        released_slots[task.equipment_code] = []
                    released_slots[task.equipment_code].append(
                        (task.planned_start, task.planned_end)
                    )
                    
                    # 删除或标记原任务
                    await db_update(db, ScheduleTask, task.id, {"status": "cancelled"})
                    
                    # 记录审计日志
                    await db_create(db, ScheduleAuditLog, {
                        "task_id": task.id,
                        "order_no": task.order_no,
                        "operation_type": "reschedule",
                        "operation_desc": f"局部重排：释放原任务时段",
                        "old_value": f"{task.planned_start} ~ {task.planned_end}",
                        "new_value": "待重新分配",
                        "user_id": user_id,
                        "user_name": user_name,
                        "is_violation": False,
                    })
            
            # 查找时间冲突的关联订单（同一设备上后续的任务）
            for task in order_tasks:
                if task.scenario_id != current_scenario.id:
                    continue
                related_tasks = await task_crud.get_by_equipment_after(
                    db, current_scenario.id, task.equipment_code, task.planned_start
                )
                for related in related_tasks:
                    if related.order_id not in modified_order_ids:
                        affected_orders.add(related.order_id)
        
        # 4. 重新计算受影响订单的排程位置
        impact_analysis = []
        total_delay_days = 0.0
        
        # 获取所有需要重排的订单
        reschedule_order_ids = list(affected_orders)
        
        # 临时执行排程计算影响
        temp_result = await ScheduleExecuteService.execute(
            db, reschedule_order_ids, params
        )
        
        # 计算每个订单的影响
        for order_id in reschedule_order_ids:
            order = await db_get_by_id(db, ScheduleOrder, order_id)
            if not order:
                continue
            
            # 获取原任务（已取消）和新任务的对比
            old_tasks = await task_crud.get_by_order_and_status(
                db, order_id, "cancelled", current_scenario.id
            )
            new_tasks = await task_crud.get_by_order_and_status(
                db, order_id, "planned", current_scenario.id
            )
            
            for old_task in old_tasks:
                # 找到对应的新任务
                matching_new = [
                    t for t in new_tasks 
                    if t.process_type == old_task.process_type
                ]
                if matching_new:
                    new_task = matching_new[0]
                    delay = new_task.planned_end - old_task.planned_end
                    delay_days = delay.total_seconds() / (24 * 3600)
                    
                    if delay_days > 0.1:  # 有显著延期
                        total_delay_days += delay_days
                        impact_analysis.append({
                            "order_id": order_id,
                            "order_no": order.order_no,
                            "process_type": old_task.process_type,
                            "equipment_code": old_task.equipment_code,
                            "original_start": old_task.planned_start.isoformat(),
                            "original_end": old_task.planned_end.isoformat(),
                            "new_start": new_task.planned_start.isoformat(),
                            "new_end": new_task.planned_end.isoformat(),
                            "delay_days": round(delay_days, 1),
                            "affected_delivery": new_task.planned_end > order.delivery_date,
                        })
        
        # 5. 生成调整建议
        return {
            "success": True,
            "affected_order_count": len(affected_orders),
            "rescheduled_count": temp_result.get("scheduled", 0),
            "total_delay_days": round(total_delay_days, 1),
            "impact_analysis": impact_analysis,
            "suggestion": {
                "action": "等待人工确认",
                "message": f"将影响 {len(affected_orders)} 个订单，总延期 {round(total_delay_days, 1)} 天",
                "can_auto_execute": total_delay_days < params.get("max_auto_delay", 24),  # 小于24小时可自动执行
            },
            "preview_result": temp_result,
        }


class RushOrderService:
    """紧急插单服务"""

    @staticmethod
    async def analyze_impact(
        db: AsyncSession, rush_order: dict[str, Any]
    ) -> dict[str, Any]:
        """分析插单影响
        
        算法逻辑：
        1. 获取当前激活的排程方案
        2. 根据产品编码和工序类型筛选可用设备
        3. 计算插单所需时间（数量/设备产能）
        4. 查找最优插入位置（最小化延期）
        5. 计算受影响订单的延期天数
        """
        from sqlalchemy import select
        
        # 获取插单信息
        product_code = rush_order.get("product_code", "")
        process_type = rush_order.get("process", "dyeing")
        quantity = float(rush_order.get("quantity", 0))
        delivery_date_str = rush_order.get("delivery_date", "")
        
        # 解析需求交付日期
        if delivery_date_str:
            try:
                required_date = datetime.strptime(str(delivery_date_str)[:10], "%Y-%m-%d")
            except Exception:
                required_date = datetime.now() + timedelta(days=7)
        else:
            required_date = datetime.now() + timedelta(days=7)
        
        # 1. 获取当前方案
        current_scenario = await scenario_crud.get_current(db)
        if not current_scenario:
            return {
                "impactOrders": [],
                "suggestTime": datetime.now().strftime("%Y-%m-%d 08:00"),
                "totalDelay": 0,
                "suggestEquipment": "",
                "message": "未找到当前激活的排程方案"
            }
        
        # 2. 获取可用设备（根据工序类型）
        equipments = await equipment_crud.get_all(db)
        available_equipments = [
            eq for eq in equipments 
            if eq.type == process_type and eq.is_active and not eq.is_fault
        ]
        
        if not available_equipments:
            return {
                "impactOrders": [],
                "suggestTime": datetime.now().strftime("%Y-%m-%d 08:00"),
                "totalDelay": 0,
                "suggestEquipment": "",
                "message": f"未找到可用的{process_type}类型设备"
            }
        
        # 3. 获取当前方案下的所有任务
        existing_tasks = await task_crud.get_by_scenario(db, current_scenario.id)
        
        # 4. 计算每个设备的插单影响，选择最优方案
        best_option = None
        min_total_delay = float('inf')
        
        for equipment in available_equipments:
            option = await RushOrderService._calculate_equipment_option(
                db, equipment, quantity, required_date, existing_tasks, product_code
            )
            if option and option["totalDelay"] < min_total_delay:
                min_total_delay = option["totalDelay"]
                best_option = option
        
        if not best_option:
            return {
                "impactOrders": [],
                "suggestTime": datetime.now().strftime("%Y-%m-%d 08:00"),
                "totalDelay": 0,
                "suggestEquipment": "",
                "message": "无法找到合适的插单方案"
            }
        
        return {
            "impactOrders": best_option["impactOrders"],
            "suggestTime": best_option["suggestTime"],
            "totalDelay": best_option["totalDelay"],
            "suggestEquipment": best_option["suggestEquipment"],
            "message": "分析完成"
        }
    
    @staticmethod
    async def _calculate_equipment_option(
        db: AsyncSession,
        equipment: ScheduleEquipment,
        quantity: float,
        required_date: datetime,
        existing_tasks: list[ScheduleTask],
        product_code: str
    ) -> dict[str, Any] | None:
        """计算指定设备的插单方案"""
        
        # 计算所需加工时间（小时）
        capacity_per_hour = equipment.capacity_per_hour or 100.0
        process_hours = quantity / capacity_per_hour
        process_duration = timedelta(hours=max(process_hours, 1))  # 最少1小时
        
        # 获取该设备上的任务
        equipment_tasks = [
            task for task in existing_tasks 
            if task.equipment_code == equipment.code and task.status == "planned"
        ]
        equipment_tasks.sort(key=lambda x: x.planned_start)
        
        # 寻找最佳插入位置
        # 策略：在设备任务队列中找到能最早完成且延期最小的位置
        
        now = datetime.now()
        work_start_hour = 8  # 工作开始时间
        work_end_hour = 20   # 工作结束时间
        
        # 计算建议开始时间（从当前时间的下一个工作时段开始）
        if now.hour < work_start_hour:
            suggest_start = now.replace(hour=work_start_hour, minute=0, second=0, microsecond=0)
        elif now.hour >= work_end_hour:
            suggest_start = (now + timedelta(days=1)).replace(hour=work_start_hour, minute=0, second=0, microsecond=0)
        else:
            suggest_start = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        
        # 考虑固定产品匹配
        if equipment.fixed_product and equipment.fixed_product != product_code:
            # 固定产品不匹配，需要换型时间（假设2小时）
            changeover_time = timedelta(hours=2)
            suggest_start += changeover_time
        
        # 尝试在不同位置插入，计算影响
        best_insert_time = suggest_start
        min_delay = float('inf')
        impact_orders = []
        
        # 情况1：在队首插入
        if equipment_tasks:
            first_task = equipment_tasks[0]
            potential_end = suggest_start + process_duration
            
            if potential_end <= first_task.planned_start:
                # 可以在队首插入，不影响其他任务
                insert_time = suggest_start
                delay = 0
                impacts = []
            else:
                # 需要推迟后续任务
                insert_time = suggest_start
                delay, impacts = RushOrderService._calculate_delay_impact(
                    equipment_tasks, potential_end, required_date
                )
            
            if delay < min_delay:
                min_delay = delay
                best_insert_time = insert_time
                impact_orders = impacts
        else:
            # 设备无任务，直接插入
            min_delay = 0
            impact_orders = []
        
        # 情况2：尝试在任务间隙插入
        for i in range(len(equipment_tasks)):
            current_task = equipment_tasks[i]
            
            # 找到可以开始的时间（当前任务结束后）
            potential_start = current_task.planned_end
            if potential_start < suggest_start:
                potential_start = suggest_start
            
            potential_end = potential_start + process_duration
            
            # 检查是否与下一个任务冲突
            if i + 1 < len(equipment_tasks):
                next_task = equipment_tasks[i + 1]
                if potential_end <= next_task.planned_start:
                    # 可以在此间隙插入，不影响后续任务
                    if 0 < min_delay:
                        min_delay = 0
                        best_insert_time = potential_start
                        impact_orders = []
                        break
                else:
                    # 需要推迟后续任务
                    delay, impacts = RushOrderService._calculate_delay_impact(
                        equipment_tasks[i+1:], potential_end, required_date
                    )
                    if delay < min_delay:
                        min_delay = delay
                        best_insert_time = potential_start
                        impact_orders = impacts
            else:
                # 在队尾插入，不影响其他任务
                if 0 < min_delay:
                    min_delay = 0
                    best_insert_time = potential_start
                    impact_orders = []
                    break
        
        return {
            "suggestEquipment": f"{equipment.code} ({equipment.name})",
            "suggestTime": best_insert_time.strftime("%Y-%m-%d %H:%M"),
            "totalDelay": round(min_delay, 1),
            "impactOrders": impact_orders,
            "equipment_code": equipment.code,
            "start_time": best_insert_time,
            "end_time": best_insert_time + process_duration
        }
    
    @staticmethod
    def _calculate_delay_impact(
        affected_tasks: list[ScheduleTask],
        new_task_end: datetime,
        required_date: datetime
    ) -> tuple[float, list[dict]]:
        """计算延期影响
        
        Returns:
            (总延期天数, 受影响订单列表)
        """
        total_delay = 0.0
        impact_orders = []
        current_shift = timedelta(0)
        
        for task in affected_tasks:
            # 计算该任务需要推迟的时间
            original_start = task.planned_start
            original_end = task.planned_end
            
            # 新任务结束时间 + 当前累积偏移量
            required_start = new_task_end + current_shift
            
            if required_start > original_start:
                # 需要推迟
                delay = required_start - original_start
                current_shift += delay
                
                # 计算延期天数
                delay_days = delay.total_seconds() / (24 * 3600)
                
                # 检查是否影响交付日期
                new_end = original_end + current_shift
                
                impact_orders.append({
                    "id": task.order_id,
                    "no": task.order_no,
                    "delayDays": round(delay_days, 1),
                    "originalEnd": original_end.strftime("%Y-%m-%d %H:%M"),
                    "newEnd": new_end.strftime("%Y-%m-%d %H:%M")
                })
                
                total_delay += delay_days
        
        return total_delay, impact_orders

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
