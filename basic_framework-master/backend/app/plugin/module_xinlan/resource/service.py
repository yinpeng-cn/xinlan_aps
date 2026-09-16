from datetime import datetime, timezone

from sqlalchemy import and_, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.tenant.model import TenantModel
from app.core.exceptions import CustomException
from app.plugin.module_xinlan.equipment.model import (
    MachineModel,
    ResourceCalendarModel,
    WorkshopModel,
)

from .model import BeamModel, CombModel
from .schema import (
    BeamCreate,
    BeamUpdate,
    CalendarCreate,
    CalendarQuery,
    CalendarUpdate,
    CombCreate,
    CombUpdate,
    ResourceQuery,
)


class ResourceService:
    """资源模块业务层：统一做租户过滤、字段转换和资源预测。"""

    @staticmethod
    async def tenant_name(session: AsyncSession, tenant_id: str) -> str:
        name = await session.scalar(select(TenantModel.name).where(TenantModel.id == int(tenant_id)))
        if not name:
            raise CustomException(msg="当前租户不存在", status_code=400)
        return name

    @staticmethod
    def _calendar_out(row: ResourceCalendarModel, workshop: WorkshopModel | None = None) -> dict:
        return {
            "id": row.id,
            "resource_type": row.resource_type,
            "resource_code": row.resource_code,
            "calendar_type": row.calendar_type,
            "start_at": row.start_at,
            "end_at": row.end_at,
            "shift_name": row.shift_name,
            "reason": row.reason,
            "source_system": row.source_system,
            "source_version": row.source_version,
            "status": row.status,
            "workshop_name": workshop.workshop_name if workshop else row.resource_code,
        }

    @classmethod
    async def calendars(cls, session: AsyncSession, tenant_id: str, query: CalendarQuery) -> list[dict]:
        # 日历既可能直接绑定车间，也可能绑定设备；设备日历需要通过设备台账
        # 反查所属车间，否则前端无法把 WEAVE-01 这类设备日历归到对应车间。
        statement = (
            select(ResourceCalendarModel, WorkshopModel)
            .outerjoin(
                MachineModel,
                and_(
                    MachineModel.tenant_id == ResourceCalendarModel.tenant_id,
                    MachineModel.machine_code == ResourceCalendarModel.resource_code,
                ),
            )
            .outerjoin(
                WorkshopModel,
                and_(
                    WorkshopModel.tenant_id == ResourceCalendarModel.tenant_id,
                    or_(
                        WorkshopModel.workshop_code == ResourceCalendarModel.resource_code,
                        WorkshopModel.id == MachineModel.workshop_id,
                    ),
                ),
            )
            .where(ResourceCalendarModel.tenant_id == tenant_id)
        )
        if query.resource_code:
            statement = statement.where(ResourceCalendarModel.resource_code == query.resource_code)
        if query.calendar_type:
            statement = statement.where(ResourceCalendarModel.calendar_type == query.calendar_type)
        if query.start_at:
            statement = statement.where(ResourceCalendarModel.end_at >= query.start_at)
        if query.end_at:
            statement = statement.where(ResourceCalendarModel.start_at <= query.end_at)
        rows = (await session.execute(statement.order_by(ResourceCalendarModel.start_at))).all()
        return [cls._calendar_out(row, workshop) for row, workshop in rows]

    @classmethod
    async def create_calendar(cls, session: AsyncSession, tenant_id: str, data: CalendarCreate) -> dict:
        now = datetime.now(timezone.utc)
        values = data.model_dump()
        if values["resource_type"] == "WORKSHOP":
            # 前端展示车间名称，数据库保存稳定的车间编码，避免后续查询和排产关联失效。
            workshop = await session.scalar(
                select(WorkshopModel).where(
                    WorkshopModel.tenant_id == tenant_id,
                    or_(
                        WorkshopModel.workshop_code == values["resource_code"],
                        WorkshopModel.workshop_name == values["resource_code"],
                    ),
                )
            )
            if workshop is not None:
                values["resource_code"] = workshop.workshop_code
        # 数据库要求结束时间非空；单点日历没有结束时间时，按开始时间落库。
        values["end_at"] = values["end_at"] or values["start_at"]
        row = ResourceCalendarModel(
            tenant_id=tenant_id,
            tenant_name=await cls.tenant_name(session, tenant_id),
            created_time=now,
            updated_time=now,
            version=1,
            **values,
        )
        session.add(row)
        await session.flush()
        return cls._calendar_out(row)

    @classmethod
    async def update_calendar(cls, session: AsyncSession, tenant_id: str, row_id: int, data: CalendarUpdate) -> dict | None:
        row = await session.scalar(select(ResourceCalendarModel).where(ResourceCalendarModel.id == row_id, ResourceCalendarModel.tenant_id == tenant_id))
        if row is None:
            return None
        for key, value in data.model_dump(exclude_unset=True).items():
            setattr(row, key, value)
        row.updated_time = datetime.now(timezone.utc)
        row.version = (row.version or 0) + 1
        await session.flush()
        return cls._calendar_out(row)

    @staticmethod
    async def delete_calendar(session: AsyncSession, tenant_id: str, row_id: int) -> bool:
        row = await session.scalar(select(ResourceCalendarModel).where(ResourceCalendarModel.id == row_id, ResourceCalendarModel.tenant_id == tenant_id))
        if row is None:
            return False
        await session.delete(row)
        return True

    @staticmethod
    def _beam_out(row: BeamModel, workshop: WorkshopModel | None = None) -> dict:
        return {"id": row.id, "beam_code": row.beam_code, "beam_type": row.beam_type, "specification": row.specification, "capacity": row.capacity, "capacity_unit": row.capacity_unit, "width": row.width, "workshop_id": row.workshop_id, "workshop_name": workshop.workshop_name if workshop else None, "location_code": row.location_code, "status": row.status, "created_time": row.created_time, "updated_time": row.updated_time}

    @classmethod
    async def beams(cls, session: AsyncSession, tenant_id: str, query: ResourceQuery) -> list[dict]:
        statement = select(BeamModel, WorkshopModel).outerjoin(WorkshopModel, and_(WorkshopModel.id == BeamModel.workshop_id, WorkshopModel.tenant_id == BeamModel.tenant_id)).where(BeamModel.tenant_id == tenant_id)
        if query.keyword:
            word = f"%{query.keyword.strip()}%"
            statement = statement.where(or_(BeamModel.beam_code.ilike(word), BeamModel.beam_type.ilike(word), BeamModel.specification.ilike(word), BeamModel.location_code.ilike(word)))
        if query.status:
            statement = statement.where(BeamModel.status == query.status)
        if query.workshop_id:
            statement = statement.where(BeamModel.workshop_id == query.workshop_id)
        rows = (await session.execute(statement.order_by(BeamModel.beam_code))).all()
        return [cls._beam_out(row, workshop) for row, workshop in rows]

    @classmethod
    async def save_beam(cls, session: AsyncSession, tenant_id: str, data: BeamCreate | BeamUpdate, row_id: int | None = None) -> dict | None:
        row = None if row_id is None else await session.scalar(select(BeamModel).where(BeamModel.id == row_id, BeamModel.tenant_id == tenant_id))
        if row_id is not None and row is None:
            return None
        if row is None:
            now = datetime.now(timezone.utc)
            row = BeamModel(
                tenant_id=tenant_id,
                tenant_name=await cls.tenant_name(session, tenant_id),
                created_time=now,
                updated_time=now,
                version=1,
                **data.model_dump(),
            )
            session.add(row)
        else:
            for key, value in data.model_dump(exclude_unset=True).items():
                setattr(row, key, value)
            row.updated_time = datetime.now(timezone.utc)
            row.version = (row.version or 0) + 1
        await session.flush()
        workshop = await session.scalar(select(WorkshopModel).where(WorkshopModel.id == row.workshop_id, WorkshopModel.tenant_id == tenant_id)) if row.workshop_id else None
        return cls._beam_out(row, workshop)

    @staticmethod
    async def delete_beam(session: AsyncSession, tenant_id: str, row_id: int) -> bool:
        row = await session.scalar(select(BeamModel).where(BeamModel.id == row_id, BeamModel.tenant_id == tenant_id))
        if row is None:
            return False
        await session.delete(row)
        return True

    @staticmethod
    def _comb_out(row: CombModel, workshop: WorkshopModel | None = None) -> dict:
        return {"id": row.id, "comb_code": row.comb_code, "comb_no": row.comb_no, "specification": row.specification, "width": row.width, "workshop_id": row.workshop_id, "workshop_name": workshop.workshop_name if workshop else None, "location_code": row.location_code, "status": row.status, "created_time": row.created_time, "updated_time": row.updated_time}

    @classmethod
    async def combs(cls, session: AsyncSession, tenant_id: str, query: ResourceQuery) -> list[dict]:
        statement = select(CombModel, WorkshopModel).outerjoin(WorkshopModel, and_(WorkshopModel.id == CombModel.workshop_id, WorkshopModel.tenant_id == CombModel.tenant_id)).where(CombModel.tenant_id == tenant_id)
        if query.keyword:
            word = f"%{query.keyword.strip()}%"
            statement = statement.where(or_(CombModel.comb_code.ilike(word), CombModel.comb_no.ilike(word), CombModel.specification.ilike(word), CombModel.location_code.ilike(word)))
        if query.status:
            statement = statement.where(CombModel.status == query.status)
        if query.workshop_id:
            statement = statement.where(CombModel.workshop_id == query.workshop_id)
        rows = (await session.execute(statement.order_by(CombModel.comb_code))).all()
        return [cls._comb_out(row, workshop) for row, workshop in rows]

    @classmethod
    async def save_comb(cls, session: AsyncSession, tenant_id: str, data: CombCreate | CombUpdate, row_id: int | None = None) -> dict | None:
        row = None if row_id is None else await session.scalar(select(CombModel).where(CombModel.id == row_id, CombModel.tenant_id == tenant_id))
        if row_id is not None and row is None:
            return None
        if row is None:
            # 钢筘编码是台账的唯一识别码；重复编码会把同一把钢筘重复计入库存。
            duplicate = await session.scalar(
                select(CombModel.id).where(
                    CombModel.tenant_id == tenant_id,
                    CombModel.comb_code == data.comb_code,
                )
            )
            if duplicate is not None:
                raise CustomException(msg="钢筘编码已存在", status_code=400)

            now = datetime.now(timezone.utc)
            row = CombModel(
                tenant_id=tenant_id,
                tenant_name=await cls.tenant_name(session, tenant_id),
                created_time=now,
                updated_time=now,
                version=1,
                **data.model_dump(),
            )
            session.add(row)
        else:
            for key, value in data.model_dump(exclude_unset=True).items():
                setattr(row, key, value)
            row.updated_time = datetime.now(timezone.utc)
            row.version = (row.version or 0) + 1
        await session.flush()
        workshop = await session.scalar(select(WorkshopModel).where(WorkshopModel.id == row.workshop_id, WorkshopModel.tenant_id == tenant_id)) if row.workshop_id else None
        return cls._comb_out(row, workshop)

    @staticmethod
    async def delete_comb(session: AsyncSession, tenant_id: str, row_id: int) -> bool:
        row = await session.scalar(select(CombModel).where(CombModel.id == row_id, CombModel.tenant_id == tenant_id))
        if row is None:
            return False
        await session.delete(row)
        return True

    @staticmethod
    async def beam_usage_history(session: AsyncSession, tenant_id: str) -> list[dict]:
        """查询织轴使用历史，用于前端按同品种、同原纱规格倒算每轴米数。"""
        rows = (
            await session.execute(
                text(
                    """
                    SELECT id, product_code, product_name, yarn_spec,
                           dye_meters, empty_beam_qty, beam_type, production_date
                    FROM public.xinlan_beam_usage_history
                    WHERE tenant_id = :tenant_id
                    ORDER BY product_code, production_date
                    """
                ),
                {"tenant_id": tenant_id},
            )
        ).mappings().all()
        return [
            {
                "id": row["id"],
                "product_code": row["product_code"],
                "product": row["product_name"],
                "product_name": row["product_name"],
                "yarn_spec": row["yarn_spec"],
                "yarnSpec": row["yarn_spec"],
                "dye_meters": float(row["dye_meters"]),
                "dyeMeters": float(row["dye_meters"]),
                "empty_beam_qty": int(row["empty_beam_qty"]),
                "emptyBeamQty": int(row["empty_beam_qty"]),
                "beam_type": row["beam_type"],
                "production_date": row["production_date"],
            }
            for row in rows
        ]
