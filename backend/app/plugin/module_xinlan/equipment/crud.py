from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .model import (
    EquipmentFaultModel,
    MachineModel,
    ResourceCalendarModel,
    ScheduleTaskModel,
    WorkshopModel,
)


class EquipmentFaultCRUD:
    """设备停机页面需要的数据访问层。"""

    @staticmethod
    async def get_device_rows(session: AsyncSession, tenant_id: str) -> list[dict]:
        result = await session.execute(
            select(
                MachineModel.id,
                MachineModel.machine_code,
                MachineModel.machine_name,
                MachineModel.machine_type,
                MachineModel.machine_model,
                MachineModel.batch_capacity,
                WorkshopModel.workshop_name,
                MachineModel.status,
                MachineModel.source_system,
                MachineModel.updated_time,
            )
            .outerjoin(
                WorkshopModel,
                and_(
                    WorkshopModel.id == MachineModel.workshop_id,
                    WorkshopModel.tenant_id == MachineModel.tenant_id,
                ),
            )
            .where(MachineModel.tenant_id == tenant_id)
            .order_by(MachineModel.machine_code)
        )
        return [dict(row) for row in result.mappings()]

    @staticmethod
    async def get_fault_rows(
        session: AsyncSession,
        tenant_id: str,
    ) -> Sequence[tuple[EquipmentFaultModel, MachineModel, WorkshopModel | None]]:
        result = await session.execute(
            select(EquipmentFaultModel, MachineModel, WorkshopModel)
            .join(
                MachineModel,
                and_(
                    MachineModel.id == EquipmentFaultModel.machine_id,
                    MachineModel.tenant_id == EquipmentFaultModel.tenant_id,
                ),
            )
            .outerjoin(
                WorkshopModel,
                and_(
                    WorkshopModel.id == MachineModel.workshop_id,
                    WorkshopModel.tenant_id == MachineModel.tenant_id,
                ),
            )
            .where(EquipmentFaultModel.tenant_id == tenant_id)
            .order_by(EquipmentFaultModel.fault_at.desc(), EquipmentFaultModel.id.desc())
        )
        return result.all()

    @staticmethod
    async def get_calendar_rows(
        session: AsyncSession,
        tenant_id: str,
    ) -> Sequence[tuple[ResourceCalendarModel, MachineModel, WorkshopModel | None]]:
        result = await session.execute(
            select(ResourceCalendarModel, MachineModel, WorkshopModel)
            .outerjoin(
                MachineModel,
                and_(
                    MachineModel.machine_code == ResourceCalendarModel.resource_code,
                    MachineModel.tenant_id == ResourceCalendarModel.tenant_id,
                ),
            )
            .outerjoin(
                WorkshopModel,
                and_(
                    WorkshopModel.id == MachineModel.workshop_id,
                    WorkshopModel.tenant_id == MachineModel.tenant_id,
                ),
            )
            .where(
                ResourceCalendarModel.tenant_id == tenant_id,
                ResourceCalendarModel.resource_type == "MACHINE",
                ResourceCalendarModel.calendar_type != "WORK",
            )
            .order_by(ResourceCalendarModel.start_at.desc(), ResourceCalendarModel.id.desc())
        )
        return result.all()

    @staticmethod
    async def get_affected_tasks(
        session: AsyncSession,
        tenant_id: str,
        machine_id: int | None,
        start_at: datetime,
        end_at: datetime | None,
    ) -> Sequence[ScheduleTaskModel]:
        if machine_id is None:
            return []
        statement = select(ScheduleTaskModel).where(
            ScheduleTaskModel.tenant_id == tenant_id,
            ScheduleTaskModel.machine_id == machine_id,
            ScheduleTaskModel.status.notin_(("CANCELLED", "COMPLETED")),
            ScheduleTaskModel.end_at > start_at,
        )
        if end_at is not None:
            statement = statement.where(ScheduleTaskModel.start_at < end_at)
        result = await session.scalars(
            statement.order_by(ScheduleTaskModel.start_at, ScheduleTaskModel.id)
        )
        return result.all()
