from datetime import datetime
from typing import Any, TypeVar

from sqlalchemy import desc, select, update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.base_crud import CRUDBase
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

T = TypeVar("T")


async def db_get_by_id(db: AsyncSession, model, obj_id: int):
    """通用: 根据ID获取单条记录"""
    result = await db.execute(select(model).where(model.id == obj_id))
    return result.scalar_one_or_none()


async def db_update(db: AsyncSession, model, obj_id: int, data: dict) -> None:
    """通用: 根据ID更新记录"""
    data["updated_time"] = datetime.now()
    await db.execute(sa_update(model).where(model.id == obj_id).values(**data))
    await db.commit()


async def db_create(db: AsyncSession, model, data: dict):
    """通用: 创建记录"""
    import uuid as _uuid
    now = datetime.now()
    data.setdefault("uuid", str(_uuid.uuid4()))
    data.setdefault("status", "0")
    data.setdefault("created_time", now)
    data.setdefault("updated_time", now)
    obj = model(**data)
    db.add(obj)
    await db.commit()
    await db.refresh(obj)
    return obj


class WorkshopCRUD(CRUDBase[ScheduleWorkshop, Any, Any]):
    """车间CRUD"""

    def __init__(self, auth=None) -> None:
        super().__init__(ScheduleWorkshop, auth)

    async def get_all(self, db: AsyncSession) -> list[ScheduleWorkshop]:
        """获取所有车间"""
        result = await db.execute(
            select(self.model).where(self.model.status == "0")
        )
        return list(result.scalars().all())

    async def get_by_code(self, db: AsyncSession, code: str) -> ScheduleWorkshop | None:
        """根据编码获取车间"""
        result = await db.execute(
            select(self.model).where(self.model.code == code, self.model.status == "0")
        )
        return result.scalar_one_or_none()


class ProductionLineCRUD(CRUDBase[ScheduleProductionLine, Any, Any]):
    """生产线CRUD"""

    def __init__(self, auth=None) -> None:
        super().__init__(ScheduleProductionLine, auth)

    async def get_all(self, db: AsyncSession) -> list[ScheduleProductionLine]:
        """获取所有生产线"""
        result = await db.execute(
            select(self.model).where(self.model.status == "0")
        )
        return list(result.scalars().all())

    async def get_by_code(self, db: AsyncSession, code: str) -> ScheduleProductionLine | None:
        """根据编码获取生产线"""
        result = await db.execute(
            select(self.model).where(self.model.code == code, self.model.status == "0")
        )
        return result.scalar_one_or_none()


class EquipmentCRUD(CRUDBase[ScheduleEquipment, Any, Any]):
    """设备CRUD"""

    def __init__(self, auth=None) -> None:
        super().__init__(ScheduleEquipment, auth)

    async def get_all(self, db: AsyncSession) -> list[ScheduleEquipment]:
        """获取所有设备"""
        result = await db.execute(
            select(self.model).where(self.model.status == "0")
        )
        return list(result.scalars().all())

    async def get_by_code(self, db: AsyncSession, code: str) -> ScheduleEquipment | None:
        """根据编码获取设备"""
        result = await db.execute(
            select(self.model).where(self.model.code == code, self.model.status == "0")
        )
        return result.scalar_one_or_none()

    async def get_by_line(self, db: AsyncSession, line_code: str) -> list[ScheduleEquipment]:
        """根据生产线获取设备"""
        result = await db.execute(
            select(self.model).where(self.model.line_code == line_code, self.model.status == "0")
        )
        return list(result.scalars().all())

    async def get_active(self, db: AsyncSession) -> list[ScheduleEquipment]:
        """获取所有启用的设备"""
        result = await db.execute(
            select(self.model).where(self.model.is_active == True, self.model.status == "0")
        )
        return list(result.scalars().all())


class ProductCRUD(CRUDBase[ScheduleProduct, Any, Any]):
    """产品CRUD"""

    def __init__(self, auth=None) -> None:
        super().__init__(ScheduleProduct, auth)

    async def get_all(self, db: AsyncSession) -> list[ScheduleProduct]:
        """获取所有产品"""
        result = await db.execute(
            select(self.model).where(self.model.status == "0")
        )
        return list(result.scalars().all())

    async def get_by_code(self, db: AsyncSession, code: str) -> ScheduleProduct | None:
        """根据编码获取产品"""
        result = await db.execute(
            select(self.model).where(self.model.code == code, self.model.status == "0")
        )
        return result.scalar_one_or_none()


class MaterialCRUD(CRUDBase[ScheduleMaterial, Any, Any]):
    """物料CRUD"""

    def __init__(self, auth=None) -> None:
        super().__init__(ScheduleMaterial, auth)

    async def get_all(self, db: AsyncSession) -> list[ScheduleMaterial]:
        """获取所有物料"""
        result = await db.execute(
            select(self.model).where(self.model.status == "0")
        )
        return list(result.scalars().all())

    async def get_by_code(self, db: AsyncSession, code: str) -> ScheduleMaterial | None:
        """根据编码获取物料"""
        result = await db.execute(
            select(self.model).where(self.model.code == code, self.model.status == "0")
        )
        return result.scalar_one_or_none()


class CustomerCRUD(CRUDBase[ScheduleCustomer, Any, Any]):
    """客户CRUD"""

    def __init__(self, auth=None) -> None:
        super().__init__(ScheduleCustomer, auth)

    async def get_all(self, db: AsyncSession) -> list[ScheduleCustomer]:
        """获取所有客户"""
        result = await db.execute(
            select(self.model).where(self.model.status == "0")
        )
        return list(result.scalars().all())

    async def get_by_code(self, db: AsyncSession, code: str) -> ScheduleCustomer | None:
        """根据编码获取客户"""
        result = await db.execute(
            select(self.model).where(self.model.code == code, self.model.status == "0")
        )
        return result.scalar_one_or_none()


class OrderCRUD(CRUDBase[ScheduleOrder, Any, Any]):
    """订单CRUD"""

    def __init__(self, auth=None) -> None:
        super().__init__(ScheduleOrder, auth)

    async def get_all(self, db: AsyncSession) -> list[ScheduleOrder]:
        """获取所有订单"""
        result = await db.execute(
            select(self.model).order_by(desc(self.model.priority_score))
        )
        return list(result.scalars().all())

    async def get_by_code(self, db: AsyncSession, code: str) -> ScheduleOrder | None:
        """根据编码获取订单"""
        result = await db.execute(
            select(self.model).where(self.model.order_no == code)
        )
        return result.scalar_one_or_none()

    async def get_pending(self, db: AsyncSession) -> list[ScheduleOrder]:
        """获取待排订单"""
        result = await db.execute(
            select(self.model)
            .where(self.model.status == "pending")
            .order_by(desc(self.model.priority_score))
        )
        return list(result.scalars().all())

    async def get_by_status(self, db: AsyncSession, status: str) -> list[ScheduleOrder]:
        """根据状态获取订单"""
        result = await db.execute(
            select(self.model).where(self.model.status == status)
        )
        return list(result.scalars().all())

    async def get_urgent_orders(self, db: AsyncSession, days: int = 3) -> list[ScheduleOrder]:
        """获取即将超期的紧急订单（A级客户且交期在指定天数内）"""
        from datetime import datetime, timedelta
        deadline = datetime.now() + timedelta(days=days)
        result = await db.execute(
            select(self.model)
            .where(
                self.model.customer_level == "A",
                self.model.delivery_date <= deadline,
                self.model.status.in_(["pending", "scheduled"]),
            )
            .order_by(self.model.delivery_date)
        )
        return list(result.scalars().all())


class TaskCRUD(CRUDBase[ScheduleTask, Any, Any]):
    """任务CRUD"""

    def __init__(self, auth=None) -> None:
        super().__init__(ScheduleTask, auth)

    async def get_all(self, db: AsyncSession) -> list[ScheduleTask]:
        """获取所有任务"""
        result = await db.execute(
            select(self.model)
        )
        return list(result.scalars().all())

    async def get_by_scenario(self, db: AsyncSession, scenario_id: int | None) -> list[ScheduleTask]:
        """根据方案获取任务，scenario_id 为 None 时查所有任务"""
        stmt = select(self.model).order_by(self.model.planned_start)
        if scenario_id is not None:
            stmt = stmt.where(self.model.scenario_id == scenario_id)
        result = await db.execute(stmt)
        return list(result.scalars().all())

    async def get_by_equipment(
        self, db: AsyncSession, equipment_code: str, start: datetime, end: datetime
    ) -> list[ScheduleTask]:
        """获取设备在时间段内的任务"""
        result = await db.execute(
            select(self.model).where(
                self.model.equipment_code == equipment_code,
                self.model.status == "0",
                self.model.planned_start < end,
                self.model.planned_end > start,
            )
        )
        return list(result.scalars().all())

    async def get_conflicts(self, db: AsyncSession, scenario_id: int) -> list[ScheduleTask]:
        """获取冲突任务"""
        result = await db.execute(
            select(self.model).where(
                self.model.scenario_id == scenario_id,
                self.model.conflict == True,
                self.model.status == "0",
            )
        )
        return list(result.scalars().all())

    async def get_by_order(self, db: AsyncSession, order_id: int) -> list[ScheduleTask]:
        """根据订单ID获取任务"""
        result = await db.execute(
            select(self.model).where(
                self.model.order_id == order_id,
                self.model.status == "0",
            )
        )
        return list(result.scalars().all())

    async def get_by_order_and_status(
        self, db: AsyncSession, order_id: int, task_status: str, scenario_id: int | None = None
    ) -> list[ScheduleTask]:
        """根据订单ID和任务状态获取任务"""
        query = select(self.model).where(
            self.model.order_id == order_id,
            self.model.status == task_status,
        )
        if scenario_id:
            query = query.where(self.model.scenario_id == scenario_id)
        result = await db.execute(query)
        return list(result.scalars().all())

    async def get_by_equipment_after(
        self, db: AsyncSession, scenario_id: int, equipment_code: str, after_time: datetime
    ) -> list[ScheduleTask]:
        """获取设备在指定时间之后的任务"""
        result = await db.execute(
            select(self.model).where(
                self.model.scenario_id == scenario_id,
                self.model.equipment_code == equipment_code,
                self.model.planned_start > after_time,
                self.model.status == "0",
            )
        )
        return list(result.scalars().all())


class ScenarioCRUD(CRUDBase[ScheduleScenario, Any, Any]):
    """方案CRUD"""

    def __init__(self, auth=None) -> None:
        super().__init__(ScheduleScenario, auth)

    async def get_all(self, db: AsyncSession) -> list[ScheduleScenario]:
        """获取所有方案"""
        result = await db.execute(
            select(self.model).where(self.model.status == "0")
        )
        return list(result.scalars().all())

    async def get_current(self, db: AsyncSession) -> ScheduleScenario | None:
        """获取当前方案"""
        result = await db.execute(
            select(self.model).where(self.model.is_current == True, self.model.status == "0")
        )
        return result.scalar_one_or_none()

    async def set_current(self, db: AsyncSession, scenario_id: int) -> None:
        """设置当前方案"""
        # 先取消所有当前方案
        await db.execute(
            select(self.model).where(self.model.is_current == True).update({"is_current": False})
        )
        # 设置新的当前方案
        await db.execute(
            select(self.model)
            .where(self.model.id == scenario_id)
            .update({"is_current": True})
        )
        await db.commit()

    async def clear_current(self, db: AsyncSession) -> None:
        """清除当前方案标记"""
        await db.execute(
            sa_update(self.model).where(self.model.is_current == True).values({"is_current": False})
        )
        await db.commit()


class AuditLogCRUD(CRUDBase[ScheduleAuditLog, Any, Any]):
    """审计日志CRUD"""

    def __init__(self, auth=None) -> None:
        super().__init__(ScheduleAuditLog, auth)

    async def get_all(self, db: AsyncSession) -> list[ScheduleAuditLog]:
        """获取所有审计日志"""
        result = await db.execute(
            select(self.model).where(self.model.status == "0")
        )
        return list(result.scalars().all())

    async def get_by_task(self, db: AsyncSession, task_id: int) -> list[ScheduleAuditLog]:
        """获取任务的审计日志"""
        result = await db.execute(
            select(self.model)
            .where(self.model.task_id == task_id, self.model.status == "0")
            .order_by(desc(self.model.created_time))
        )
        return list(result.scalars().all())


class EquipmentFaultCRUD(CRUDBase[ScheduleEquipmentFault, Any, Any]):
    """设备故障CRUD"""

    def __init__(self, auth=None) -> None:
        super().__init__(ScheduleEquipmentFault, auth)

    async def get_all(self, db: AsyncSession) -> list[ScheduleEquipmentFault]:
        """获取所有故障"""
        result = await db.execute(
            select(self.model).where(self.model.status == "0")
        )
        return list(result.scalars().all())

    async def get_active(self, db: AsyncSession) -> list[ScheduleEquipmentFault]:
        """获取未解决的故障"""
        result = await db.execute(
            select(self.model).where(self.model.is_resolved == False, self.model.status == "0")
        )
        return list(result.scalars().all())

    async def get_active_faults(self, db: AsyncSession) -> list[ScheduleEquipmentFault]:
        """获取未解决的故障（别名）"""
        return await self.get_active(db)


class MaterialAlertCRUD(CRUDBase[ScheduleMaterialAlert, Any, Any]):
    """物料预警CRUD"""

    def __init__(self, auth=None) -> None:
        super().__init__(ScheduleMaterialAlert, auth)

    async def get_all(self, db: AsyncSession) -> list[ScheduleMaterialAlert]:
        """获取所有物料预警"""
        result = await db.execute(
            select(self.model).where(self.model.status == "0")
        )
        return list(result.scalars().all())


class HistoryRecordCRUD(CRUDBase[ScheduleHistoryRecord, Any, Any]):
    """历史记录CRUD"""

    def __init__(self, auth=None) -> None:
        super().__init__(ScheduleHistoryRecord, auth)

    async def get_all(self, db: AsyncSession) -> list[ScheduleHistoryRecord]:
        """获取所有历史记录"""
        result = await db.execute(
            select(self.model).where(self.model.status == "0")
        )
        return list(result.scalars().all())

    async def search_similar(
        self, db: AsyncSession, product_code: str | None, scale: str | None, type: str | None
    ) -> list[ScheduleHistoryRecord]:
        """搜索相似场景"""
        query = select(self.model).where(self.model.status == "0")
        if product_code:
            query = query.where(self.model.product_code == product_code)
        if scale:
            query = query.where(self.model.order_scale == scale)
        if type:
            query = query.where(self.model.scenario_type == type)
        result = await db.execute(query.order_by(desc(self.model.id)).limit(10))
        return list(result.scalars().all())


class ConfigCRUD(CRUDBase[ScheduleConfig, Any, Any]):
    """配置CRUD"""

    def __init__(self, auth=None) -> None:
        super().__init__(ScheduleConfig, auth)

    async def get_all(self, db: AsyncSession) -> list[ScheduleConfig]:
        """获取所有配置"""
        result = await db.execute(
            select(self.model).where(self.model.status == "0")
        )
        return list(result.scalars().all())

    async def get_by_key(self, db: AsyncSession, key: str) -> ScheduleConfig | None:
        """根据key获取配置"""
        result = await db.execute(
            select(self.model).where(self.model.config_key == key, self.model.status == "0")
        )
        return result.scalar_one_or_none()


# 实例CRUD对象
workshop_crud = WorkshopCRUD()
production_line_crud = ProductionLineCRUD()
equipment_crud = EquipmentCRUD()
product_crud = ProductCRUD()
material_crud = MaterialCRUD()
customer_crud = CustomerCRUD()
order_crud = OrderCRUD()
task_crud = TaskCRUD()
scenario_crud = ScenarioCRUD()
audit_log_crud = AuditLogCRUD()
equipment_fault_crud = EquipmentFaultCRUD()
material_alert_crud = MaterialAlertCRUD()
history_record_crud = HistoryRecordCRUD()
config_crud = ConfigCRUD()
