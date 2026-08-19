from sqlalchemy.ext.asyncio import AsyncSession

from .crud import EquipmentFaultCRUD
from .model import EquipmentFaultModel, MachineModel, ResourceCalendarModel, WorkshopModel
from .schema import EquipmentFaultQueryParam


class EquipmentFaultService:
    """把设备故障和非工作日历统一为停机页面的数据。"""

    RECOVERED_FAULT_STATUS = {"RESTORED", "CLOSED", "RECOVERED"}
    RECOVERING_FAULT_STATUS = {"RECOVERING", "PENDING_RECOVERY"}

    @staticmethod
    def _calendar_type(value: str) -> str:
        return {
            "MAINTENANCE": "maintenance",
            "REPAIR": "repair",
            "LOCKED": "locked",
            "LOCK": "locked",
        }.get(value.upper(), "maintenance")

    @classmethod
    def _fault_status(cls, value: str) -> str:
        normal = value.upper()
        if normal in cls.RECOVERED_FAULT_STATUS:
            return "recovered"
        if normal in cls.RECOVERING_FAULT_STATUS:
            return "recovering"
        return "unavailable"

    @staticmethod
    def _calendar_status(value: str) -> str:
        return "recovered" if value.upper() in {"CLOSED", "RECOVERED", "INACTIVE"} else "unavailable"

    @staticmethod
    def _workshop_name(workshop: WorkshopModel | None) -> str:
        return workshop.workshop_name if workshop is not None else "未分配车间"

    @classmethod
    async def _with_affected_tasks(
        cls,
        session: AsyncSession,
        tenant_id: str,
        data: dict,
        machine_id: int | None,
    ) -> dict:
        tasks = await EquipmentFaultCRUD.get_affected_tasks(
            session,
            tenant_id,
            machine_id,
            data["start_at"],
            data["actual_recover_at"] or data["expected_recover_at"],
        )
        data["affected_tasks"] = [
            {
                "task_no": task.task_no,
                "status": task.status,
                "start_at": task.start_at,
                "end_at": task.end_at,
                "warning_text": task.warning_text,
            }
            for task in tasks
        ]
        data["affected_task_count"] = len(tasks)
        return data

    @classmethod
    async def _fault_to_dict(
        cls,
        session: AsyncSession,
        tenant_id: str,
        fault: EquipmentFaultModel,
        machine: MachineModel,
        workshop: WorkshopModel | None,
    ) -> dict:
        data = {
            "record_id": f"fault:{fault.id}",
            "record_type": "fault",
            "source_no": fault.fault_no,
            "source": machine.source_system or "MES",
            "workshop": cls._workshop_name(workshop),
            "device_code": machine.machine_code,
            "device_name": machine.machine_name,
            "type": "fault",
            "status": cls._fault_status(fault.status),
            "reason": fault.fault_description,
            "start_at": fault.fault_at,
            "expected_recover_at": fault.expected_recover_at,
            "actual_recover_at": fault.actual_recover_at,
            "severity": fault.severity,
            "last_sync_at": fault.updated_time or machine.updated_time,
        }
        return await cls._with_affected_tasks(session, tenant_id, data, machine.id)

    @classmethod
    async def _calendar_to_dict(
        cls,
        session: AsyncSession,
        tenant_id: str,
        calendar: ResourceCalendarModel,
        machine: MachineModel | None,
        workshop: WorkshopModel | None,
    ) -> dict:
        data = {
            "record_id": f"calendar:{calendar.id}",
            "record_type": "calendar",
            "source_no": f"CAL-{calendar.id}",
            "source": calendar.source_system
            or (machine.source_system if machine is not None else None)
            or "MES",
            "workshop": cls._workshop_name(workshop),
            "device_code": machine.machine_code if machine else calendar.resource_code,
            "device_name": machine.machine_name if machine else calendar.resource_code,
            "type": cls._calendar_type(calendar.calendar_type),
            "status": cls._calendar_status(calendar.status),
            "reason": calendar.reason,
            "start_at": calendar.start_at,
            "expected_recover_at": calendar.end_at,
            "actual_recover_at": None,
            "severity": None,
            "last_sync_at": calendar.updated_time,
        }
        return await cls._with_affected_tasks(
            session,
            tenant_id,
            data,
            machine.id if machine is not None else None,
        )

    @staticmethod
    def _matches(data: dict, query: EquipmentFaultQueryParam) -> bool:
        if not query.include_recovered and data["status"] == "recovered":
            return False
        if query.keyword:
            text = " ".join(
                str(data.get(key) or "")
                for key in ("source_no", "device_code", "device_name", "reason")
            ).lower()
            if query.keyword.strip().lower() not in text:
                return False
        if query.workshop and data["workshop"] != query.workshop:
            return False
        if query.fault_type and data["type"] != query.fault_type:
            return False
        if query.status and data["status"] != query.status:
            return False
        if query.source and data["source"] != query.source:
            return False
        return True

    @classmethod
    async def get_list_service(
        cls,
        session: AsyncSession,
        tenant_id: str,
        query: EquipmentFaultQueryParam,
    ) -> list[dict]:
        rows = []
        for fault, machine, workshop in await EquipmentFaultCRUD.get_fault_rows(session, tenant_id):
            rows.append(await cls._fault_to_dict(session, tenant_id, fault, machine, workshop))
        for calendar, machine, workshop in await EquipmentFaultCRUD.get_calendar_rows(session, tenant_id):
            rows.append(
                await cls._calendar_to_dict(session, tenant_id, calendar, machine, workshop)
            )
        rows = [row for row in rows if cls._matches(row, query)]
        return sorted(rows, key=lambda row: row["start_at"], reverse=True)

    @classmethod
    async def get_detail_service(
        cls,
        session: AsyncSession,
        tenant_id: str,
        record_id: str,
    ) -> dict | None:
        rows = await cls.get_list_service(
            session,
            tenant_id,
            EquipmentFaultQueryParam(None, None, None, None, None, True),
        )
        return next((row for row in rows if row["record_id"] == record_id), None)

    @staticmethod
    def summary(rows: list[dict]) -> dict:
        active = [row for row in rows if row["status"] != "recovered"]
        timestamps = [row["last_sync_at"] for row in rows if row["last_sync_at"] is not None]
        return {
            "unavailable_device_count": len({row["device_code"] for row in active}),
            "maintenance_or_repair_count": sum(
                row["type"] in {"maintenance", "repair"} for row in active
            ),
            "pending_recovery_count": sum(
                row["status"] == "recovering" for row in active
            ),
            "affected_task_count": sum(row["affected_task_count"] for row in active),
            "last_sync_at": max(timestamps) if timestamps else None,
        }
