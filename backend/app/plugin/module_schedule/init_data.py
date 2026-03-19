from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.plugin.module_schedule.crud import (
    db_create,
    config_crud,
    customer_crud,
    equipment_crud,
    equipment_fault_crud,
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
    ScheduleCustomer,
    ScheduleEquipment,
    ScheduleEquipmentFault,
    ScheduleMaterial,
    ScheduleOrder,
    ScheduleProduct,
    ScheduleProductionLine,
    ScheduleScenario,
    ScheduleTask,
    ScheduleWorkshop,
)


async def init_schedule_data(db: AsyncSession) -> None:
    """初始化排程模块测试数据"""
    
    # 1. 创建车间
    workshops = [
        {"code": "WS-01", "name": "染色车间", "description": "负责染色工序"},
        {"code": "WS-02", "name": "织造车间", "description": "负责织造工序"},
    ]
    for ws in workshops:
        existing = await workshop_crud.get_by_code(db, ws["code"])
        if not existing:
            await workshop_crud.create(db, ws)
    
    # 2. 创建生产线
    lines = [
        {"code": "LINE-01", "name": "染色线A", "workshop_code": "WS-01"},
        {"code": "LINE-02", "name": "染色线B", "workshop_code": "WS-01"},
        {"code": "LINE-03", "name": "织造线A", "workshop_code": "WS-02"},
        {"code": "LINE-04", "name": "织造线B", "workshop_code": "WS-02"},
    ]
    for line in lines:
        existing = await production_line_crud.get_by_code(db, line["code"])
        if not existing:
            await production_line_crud.create(db, line)
    
    # 3. 创建设备
    equipments = [
        {"code": "DY-001", "name": "染色机-01", "line_code": "LINE-01", "type": "染色", "fixed_product": None},
        {"code": "DY-002", "name": "染色机-02", "line_code": "LINE-01", "type": "染色", "fixed_product": "PRD-001"},
        {"code": "DY-003", "name": "染色机-03", "line_code": "LINE-02", "type": "染色", "fixed_product": None},
        {"code": "ZZ-001", "name": "织造机-01", "line_code": "LINE-03", "type": "织造", "fixed_product": None},
        {"code": "ZZ-002", "name": "织造机-02", "line_code": "LINE-03", "type": "织造", "fixed_product": "PRD-002"},
        {"code": "ZZ-003", "name": "织造机-03", "line_code": "LINE-04", "type": "织造", "fixed_product": None},
    ]
    for eq in equipments:
        existing = await equipment_crud.get_by_code(db, eq["code"])
        if not existing:
            await equipment_crud.create(db, eq)
    
    # 4. 创建产品
    products = [
        {"code": "PRD-001", "name": "白坯布-A级", "spec": "100D*100D", "unit": "米"},
        {"code": "PRD-002", "name": "白坯布-B级", "spec": "75D*75D", "unit": "米"},
        {"code": "PRD-003", "name": "染色布-红色", "spec": "100D*100D", "unit": "米"},
        {"code": "PRD-004", "name": "染色布-蓝色", "spec": "75D*75D", "unit": "米"},
    ]
    for prod in products:
        existing = await product_crud.get_by_code(db, prod["code"])
        if not existing:
            await product_crud.create(db, prod)
    
    # 5. 创建物料
    materials = [
        {"code": "MAT-001", "name": "涤纶纱线-100D", "current_stock": 5000, "safety_stock": 1000, "in_transit": 2000},
        {"code": "MAT-002", "name": "涤纶纱线-75D", "current_stock": 3000, "safety_stock": 800, "in_transit": 1500},
        {"code": "MAT-003", "name": "红色染料", "current_stock": 500, "safety_stock": 100, "in_transit": 200},
        {"code": "MAT-004", "name": "蓝色染料", "current_stock": 300, "safety_stock": 100, "in_transit": 0},
    ]
    for mat in materials:
        existing = await material_crud.get_by_code(db, mat["code"])
        if not existing:
            await material_crud.create(db, mat)
    
    # 6. 创建客户
    customers = [
        {"code": "CUS-001", "name": "华东纺织", "level": "A"},
        {"code": "CUS-002", "name": "南方制衣", "level": "B"},
        {"code": "CUS-003", "name": "北方印染", "level": "A"},
        {"code": "CUS-004", "name": "西部服装", "level": "C"},
    ]
    for cust in customers:
        existing = await customer_crud.get_by_code(db, cust["code"])
        if not existing:
            await customer_crud.create(db, cust)
    
    # 7. 创建订单
    orders = [
        {
            "order_no": "ORD-2024001",
            "customer_code": "CUS-001",
            "customer_name": "华东纺织",
            "customer_level": "A",
            "product_code": "PRD-001",
            "product_name": "白坯布-A级",
            "quantity": 5000,
            "delivery_date": datetime.now() + timedelta(days=15),
            "amount": 50000,
            "priority_score": 85.5,
            "material_ready": True,
            "status": "pending",
            "process_type": "dyeing",
        },
        {
            "order_no": "ORD-2024002",
            "customer_code": "CUS-002",
            "customer_name": "南方制衣",
            "customer_level": "B",
            "product_code": "PRD-002",
            "product_name": "白坯布-B级",
            "quantity": 3000,
            "delivery_date": datetime.now() + timedelta(days=20),
            "amount": 24000,
            "priority_score": 72.3,
            "material_ready": False,
            "status": "pending",
            "process_type": "weaving",
        },
        {
            "order_no": "ORD-2024003",
            "customer_code": "CUS-003",
            "customer_name": "北方印染",
            "customer_level": "A",
            "product_code": "PRD-003",
            "product_name": "染色布-红色",
            "quantity": 8000,
            "delivery_date": datetime.now() + timedelta(days=10),
            "amount": 80000,
            "priority_score": 92.1,
            "material_ready": True,
            "status": "scheduled",
            "process_type": "dyeing",
        },
        {
            "order_no": "ORD-2024004",
            "customer_code": "CUS-004",
            "customer_name": "西部服装",
            "customer_level": "C",
            "product_code": "PRD-004",
            "product_name": "染色布-蓝色",
            "quantity": 2000,
            "delivery_date": datetime.now() + timedelta(days=25),
            "amount": 16000,
            "priority_score": 58.7,
            "material_ready": False,
            "status": "pending",
            "process_type": "dyeing",
        },
    ]
    for order in orders:
        existing = await order_crud.get_by_code(db, order["order_no"])
        if not existing:
            await order_crud.create(db, order)
    
    # 8. 创建方案
    scenarios = [
        {"name": "默认方案", "description": "系统默认排程方案", "is_active": True, "is_current": True},
        {"name": "优化方案A", "description": "高利用率优化方案", "is_active": True, "is_current": False},
        {"name": "优化方案B", "description": "低延迟优化方案", "is_active": True, "is_current": False},
    ]
    for sc in scenarios:
        existing = await scenario_crud.get_by_field(db, "name", sc["name"])
        if not existing:
            await scenario_crud.create(db, sc)
    
    # 9. 创建任务
    tasks = [
        {
            "order_no": "ORD-2024003",
            "order_id": 3,
            "equipment_code": "DY-001",
            "equipment_name": "染色机-01",
            "process_type": "dyeing",
            "planned_start": datetime.now() + timedelta(days=1),
            "planned_end": datetime.now() + timedelta(days=3),
            "quantity": 8000,
            "priority_score": 92.1,
            "conflict": False,
            "violation": False,
            "scenario_id": 1,
            "status": "planned",
        },
        {
            "order_no": "ORD-2024001",
            "order_id": 1,
            "equipment_code": "DY-002",
            "equipment_name": "染色机-02",
            "process_type": "dyeing",
            "planned_start": datetime.now() + timedelta(days=2),
            "planned_end": datetime.now() + timedelta(days=5),
            "quantity": 5000,
            "priority_score": 85.5,
            "conflict": True,
            "conflict_reason": "与ORD-2024003时间重叠",
            "violation": False,
            "scenario_id": 1,
            "status": "planned",
        },
    ]
    for task in tasks:
        # 检查是否已存在相同订单和设备的任务
        from sqlalchemy import select
        from app.plugin.module_schedule.model import ScheduleTask
        result = await db.execute(
            select(ScheduleTask).where(
                ScheduleTask.order_no == task["order_no"],
                ScheduleTask.equipment_code == task["equipment_code"],
                ScheduleTask.status == "0"
            )
        )
        existing = result.scalar_one_or_none()
        if not existing:
            await task_crud.create(db, task)
    
    # 10. 创建设备故障
    faults = [
        {
            "equipment_code": "ZZ-002",
            "start_time": datetime.now() - timedelta(hours=2),
            "reason": "机械故障-轴承损坏",
            "is_resolved": False,
        },
    ]
    for fault in faults:
        await equipment_fault_crud.create(db, fault)
    
    # 11. 创建审计日志模拟数据
    from sqlalchemy import select as sa_select
    audit_count_result = await db.execute(sa_select(ScheduleAuditLog).limit(1))
    if audit_count_result.scalar_one_or_none() is None:
        audit_logs = [
            {
                "task_id": 1,
                "order_no": "ORD-2024003",
                "operation_type": "adjust_time",
                "operation_desc": "客户要求提前交货，将任务开始时间提前2天",
                "old_value": f"{(datetime.now() + timedelta(days=3)).strftime('%Y-%m-%d %H:%M')} ~ {(datetime.now() + timedelta(days=5)).strftime('%Y-%m-%d %H:%M')}",
                "new_value": f"{(datetime.now() + timedelta(days=1)).strftime('%Y-%m-%d %H:%M')} ~ {(datetime.now() + timedelta(days=3)).strftime('%Y-%m-%d %H:%M')}",
                "user_id": 1,
                "user_name": "admin",
                "is_violation": False,
            },
            {
                "task_id": 2,
                "order_no": "ORD-2024001",
                "operation_type": "move_equipment",
                "operation_desc": "染色机-02发生临时故障，将任务迁移至染色机-03",
                "old_value": "DY-002",
                "new_value": "DY-003",
                "user_id": 1,
                "user_name": "admin",
                "is_violation": False,
            },
            {
                "task_id": 1,
                "order_no": "ORD-2024003",
                "operation_type": "move_equipment",
                "operation_desc": "违规将固定产品设备分配给非指定产品订单，需授权审批",
                "old_value": "DY-001",
                "new_value": "DY-002",
                "user_id": 2,
                "user_name": "操作员张三",
                "is_violation": True,
            },
            {
                "task_id": 2,
                "order_no": "ORD-2024001",
                "operation_type": "adjust_time",
                "operation_desc": "因物料到货延迟，将任务计划结束时间顺延1天",
                "old_value": f"{(datetime.now() + timedelta(days=4)).strftime('%Y-%m-%d %H:%M')} ~ {(datetime.now() + timedelta(days=6)).strftime('%Y-%m-%d %H:%M')}",
                "new_value": f"{(datetime.now() + timedelta(days=4)).strftime('%Y-%m-%d %H:%M')} ~ {(datetime.now() + timedelta(days=7)).strftime('%Y-%m-%d %H:%M')}",
                "user_id": 1,
                "user_name": "admin",
                "is_violation": False,
            },
            {
                "task_id": 1,
                "order_no": "ORD-2024003",
                "operation_type": "reschedule",
                "operation_desc": "局部重排：因ORD-2024004紧急插单，释放DY-001原任务时段并重新分配",
                "old_value": f"{(datetime.now() + timedelta(days=1)).strftime('%Y-%m-%d %H:%M')} ~ {(datetime.now() + timedelta(days=3)).strftime('%Y-%m-%d %H:%M')}",
                "new_value": "待重新分配",
                "user_id": 1,
                "user_name": "admin",
                "is_violation": False,
            },
            {
                "task_id": 2,
                "order_no": "ORD-2024002",
                "operation_type": "adjust_time",
                "operation_desc": "优化排程方案，将织造任务起始时间调整以减少设备等待",
                "old_value": f"{(datetime.now() + timedelta(days=5)).strftime('%Y-%m-%d %H:%M')} ~ {(datetime.now() + timedelta(days=8)).strftime('%Y-%m-%d %H:%M')}",
                "new_value": f"{(datetime.now() + timedelta(days=4)).strftime('%Y-%m-%d %H:%M')} ~ {(datetime.now() + timedelta(days=7)).strftime('%Y-%m-%d %H:%M')}",
                "user_id": 1,
                "user_name": "admin",
                "is_violation": False,
            },
            {
                "task_id": 1,
                "order_no": "ORD-2024004",
                "operation_type": "move_equipment",
                "operation_desc": "紧急插单处理：将ORD-2024004分配至DY-003设备，优先处理紧急客户需求",
                "old_value": "",
                "new_value": "DY-003",
                "user_id": 1,
                "user_name": "admin",
                "is_violation": False,
            },
            {
                "task_id": 2,
                "order_no": "ORD-2024001",
                "operation_type": "adjust_time",
                "operation_desc": "设备维保计划变更，任务整体后移半天",
                "old_value": f"{(datetime.now() + timedelta(days=2)).strftime('%Y-%m-%d %H:%M')} ~ {(datetime.now() + timedelta(days=5)).strftime('%Y-%m-%d %H:%M')}",
                "new_value": f"{(datetime.now() + timedelta(days=2, hours=12)).strftime('%Y-%m-%d %H:%M')} ~ {(datetime.now() + timedelta(days=5, hours=12)).strftime('%Y-%m-%d %H:%M')}",
                "user_id": 2,
                "user_name": "操作员李四",
                "is_violation": False,
            },
        ]
        for log_data in audit_logs:
            await db_create(db, ScheduleAuditLog, log_data)

    # 12. 创建配置
    configs = [
        {"config_key": "date_weight", "config_value": "30", "config_type": "number", "description": "交期权重"},
        {"config_key": "customer_weight", "config_value": "25", "config_type": "number", "description": "客户等级权重"},
        {"config_key": "amount_weight", "config_value": "20", "config_type": "number", "description": "订单金额权重"},
        {"config_key": "payment_weight", "config_value": "15", "config_type": "number", "description": "付款风险权重"},
        {"config_key": "material_weight", "config_value": "10", "config_type": "number", "description": "物料齐套权重"},
    ]
    for cfg in configs:
        existing = await config_crud.get_by_key(db, cfg["config_key"])
        if not existing:
            await config_crud.create(db, cfg)
    
    await db.commit()
