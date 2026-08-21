from datetime import datetime, timedelta, timezone
from decimal import Decimal
from math import ceil
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import CustomException
from app.plugin.module_xinlan.equipment.model import (
    MachineModel,
    ResourceCalendarModel,
    ScheduleTaskModel,
    WorkshopModel,
)
from app.plugin.module_xinlan.process_route.model import ProcessOperationModel

from .model import (
    ScheduleChangeAuditModel,
    ScheduleLockEventModel,
    SchedulePlanMetricModel,
    SchedulePlanModel,
    ScheduleResourceReservationModel,
    ScheduleSnapshotModel,
)
from .schema import (
    ScheduleAdjustSchema,
    ScheduleConfirmSchema,
    ScheduleGenerateSchema,
    ScheduleLockSchema,
)


class ScheduleService:
    """计划排产服务：读取已持久化方案，并管理确认、锁定和调整状态。"""

    @staticmethod
    def _task_out(task: ScheduleTaskModel) -> dict:
        return {
            "id": task.id,
            "task_no": task.task_no,
            "plan_id": task.plan_id,
            "batch_id": task.batch_id,
            "process_operation_id": task.process_operation_id,
            "machine_id": task.machine_id,
            "beam_id": task.beam_id,
            "start_at": task.start_at,
            "end_at": task.end_at,
            "status": task.status,
            "lock_state": task.lock_state,
            "sequence_no": task.sequence_no,
            "warning_text": task.warning_text,
        }

    @staticmethod
    def _task_audit_value(task: ScheduleTaskModel) -> dict:
        """审计表使用 JSONB，时间字段先转换为 ISO 字符串。"""
        value = ScheduleService._task_out(task)
        return {
            key: item.isoformat() if isinstance(item, datetime) else item
            for key, item in value.items()
        }

    @staticmethod
    def _overlaps(start_at: datetime, end_at: datetime, other_start: datetime, other_end: datetime) -> bool:
        """两个时间窗只要交叉，就不能同时占用同一台设备。"""
        return start_at < other_end and end_at > other_start

    @staticmethod
    def _operation_minutes(operation: ProcessOperationModel, quantity: Decimal) -> int:
        """把工艺卡的准备、换型和单位工时合成一个任务时长。"""
        standard_qty = Decimal(str(operation.standard_qty or 1))
        work_count = max(1, ceil(quantity / standard_qty))
        return max(1, (operation.setup_minutes or 0) + (operation.changeover_minutes or 0) + work_count * (operation.standard_minutes or 0))

    @classmethod
    def _has_resource_conflict(
        cls,
        machine: MachineModel,
        start_at: datetime,
        end_at: datetime,
        task_windows: list[ScheduleTaskModel],
        reservations: list[ScheduleResourceReservationModel],
        calendars: list[ResourceCalendarModel],
        exclude_task_id: int | None = None,
    ) -> bool:
        """统一检查已锁任务、已占用资源和设备停机日历。"""
        for task in task_windows:
            if task.id != exclude_task_id and task.machine_id == machine.id and cls._overlaps(start_at, end_at, task.start_at, task.end_at):
                return True
        for reservation in reservations:
            if reservation.resource_code == machine.machine_code and cls._overlaps(start_at, end_at, reservation.reserved_from, reservation.reserved_to):
                return True
        for calendar in calendars:
            if calendar.resource_code == machine.machine_code and cls._overlaps(start_at, end_at, calendar.start_at, calendar.end_at or datetime.max.replace(tzinfo=timezone.utc)):
                return True
        return False

    @classmethod
    def _find_available_window(
        cls,
        machine: MachineModel,
        earliest: datetime,
        minutes: int,
        task_windows: list[ScheduleTaskModel],
        reservations: list[ScheduleResourceReservationModel],
        calendars: list[ResourceCalendarModel],
    ) -> tuple[datetime, datetime] | None:
        """从最早允许时间开始向后找一个没有冲突的连续时间窗。"""
        start_at = earliest
        for _ in range(365):
            end_at = start_at + timedelta(minutes=minutes)
            if not cls._has_resource_conflict(machine, start_at, end_at, task_windows, reservations, calendars):
                return start_at, end_at
            blockers = [
                task.end_at for task in task_windows if task.machine_id == machine.id and cls._overlaps(start_at, end_at, task.start_at, task.end_at)
            ] + [
                reservation.reserved_to for reservation in reservations if reservation.resource_code == machine.machine_code and cls._overlaps(start_at, end_at, reservation.reserved_from, reservation.reserved_to)
            ] + [
                calendar.end_at for calendar in calendars if calendar.resource_code == machine.machine_code and calendar.end_at and cls._overlaps(start_at, end_at, calendar.start_at, calendar.end_at)
            ]
            start_at = max(blockers) if blockers else start_at + timedelta(days=1)
        return None

    @classmethod
    async def _plan_out(cls, session: AsyncSession, plan: SchedulePlanModel) -> dict:
        tasks = (
            await session.scalars(
                select(ScheduleTaskModel)
                .where(
                    ScheduleTaskModel.tenant_id == plan.tenant_id,
                    ScheduleTaskModel.plan_id == plan.id,
                )
                .order_by(ScheduleTaskModel.start_at, ScheduleTaskModel.sequence_no)
            )
        ).all()
        metrics = (
            await session.scalars(
                select(SchedulePlanMetricModel)
                .where(
                    SchedulePlanMetricModel.tenant_id == plan.tenant_id,
                    SchedulePlanMetricModel.plan_id == plan.id,
                )
                .order_by(SchedulePlanMetricModel.id)
            )
        ).all()
        return {
            "id": plan.id,
            "plan_no": plan.plan_no,
            "plan_name": plan.plan_name,
            "snapshot_id": plan.snapshot_id,
            "status": plan.status,
            "version": plan.version,
            "objective_value": plan.objective_value,
            "solver_status": plan.solver_status,
            "generated_at": plan.generated_at,
            "confirmed_at": plan.confirmed_at,
            "summary": plan.summary or {},
            "metrics": [
                {
                    "code": metric.metric_code,
                    "name": metric.metric_name,
                    "value": metric.metric_value,
                    "unit": metric.metric_unit,
                }
                for metric in metrics
            ],
            "tasks": [cls._task_out(task) for task in tasks],
        }

    @classmethod
    async def list_plans(
        cls,
        session: AsyncSession,
        tenant_id: str,
        plan_id: int | None = None,
        status: str | None = None,
    ) -> list[dict]:
        statement = select(SchedulePlanModel).where(SchedulePlanModel.tenant_id == tenant_id)
        if plan_id is not None:
            statement = statement.where(SchedulePlanModel.id == plan_id)
        if status:
            statement = statement.where(SchedulePlanModel.status == status)
        plans = (
            await session.scalars(
                statement.order_by(SchedulePlanModel.generated_at.desc(), SchedulePlanModel.id.desc())
            )
        ).all()
        return [await cls._plan_out(session, plan) for plan in plans]

    @classmethod
    async def list_tasks(
        cls,
        session: AsyncSession,
        tenant_id: str,
        plan_id: int | None = None,
        status: str | None = None,
    ) -> list[dict]:
        statement = select(ScheduleTaskModel).where(ScheduleTaskModel.tenant_id == tenant_id)
        if plan_id is not None:
            statement = statement.where(ScheduleTaskModel.plan_id == plan_id)
        if status:
            statement = statement.where(ScheduleTaskModel.status == status)
        tasks = (
            await session.scalars(
                statement.order_by(ScheduleTaskModel.start_at, ScheduleTaskModel.sequence_no)
            )
        ).all()
        return [cls._task_out(task) for task in tasks]

    @classmethod
    async def overview(cls, session: AsyncSession, tenant_id: str) -> dict:
        plans = await cls.list_plans(session, tenant_id)
        current = plans[0] if plans else None
        return {
            "current_plan": current,
            "plan_count": len(plans),
            "task_count": len(current["tasks"]) if current else 0,
            "plans": plans,
            "mode": "LOCAL_DATABASE",
        }

    @staticmethod
    async def _get_plan(session: AsyncSession, tenant_id: str, plan_id: int) -> SchedulePlanModel:
        plan = await session.scalar(
            select(SchedulePlanModel).where(
                SchedulePlanModel.id == plan_id,
                SchedulePlanModel.tenant_id == tenant_id,
            )
        )
        if plan is None:
            raise CustomException(msg="排产方案不存在", status_code=404)
        return plan

    @staticmethod
    async def _get_task(session: AsyncSession, tenant_id: str, task_id: int) -> ScheduleTaskModel:
        task = await session.scalar(
            select(ScheduleTaskModel).where(
                ScheduleTaskModel.id == task_id,
                ScheduleTaskModel.tenant_id == tenant_id,
            )
        )
        if task is None:
            raise CustomException(msg="排产任务不存在", status_code=404)
        return task

    @classmethod
    async def generate_plan(
        cls,
        session: AsyncSession,
        tenant_id: str,
        data: ScheduleGenerateSchema,
        operator_id: int | None,
    ) -> dict:
        """按批次顺序生成最小可用试排；试排不占用资源，锁定时才会占用。"""
        batch_rows = (
            await session.execute(
                text(
                    """
                    SELECT id, tenant_name, batch_no, route_id, quantity, material_ready_at
                    FROM public.xinlan_production_batch
                    WHERE tenant_id = :tenant_id
                      AND status IN ('READY', 'SCHEDULED')
                      AND material_ready_at IS NOT NULL
                    ORDER BY material_ready_at, id
                    """
                ),
                {"tenant_id": tenant_id},
            )
        ).mappings().all()
        if not batch_rows:
            raise CustomException(msg="没有可试排的齐料生产批次", status_code=400)

        machines = (
            await session.scalars(
                select(MachineModel)
                .where(MachineModel.tenant_id == tenant_id, MachineModel.status == "AVAILABLE")
                .order_by(MachineModel.priority_no, MachineModel.id)
            )
        ).all()
        if not machines:
            raise CustomException(msg="没有可用设备，无法生成试排方案", status_code=400)

        task_windows = (
            await session.scalars(
                select(ScheduleTaskModel).where(
                    ScheduleTaskModel.tenant_id == tenant_id,
                    (ScheduleTaskModel.lock_state == "LOCKED") | (ScheduleTaskModel.status.in_(("RUNNING", "IN_PROGRESS"))),
                )
            )
        ).all()
        reservations = (
            await session.scalars(
                select(ScheduleResourceReservationModel).where(
                    ScheduleResourceReservationModel.tenant_id == tenant_id,
                    ScheduleResourceReservationModel.status == "HELD",
                    ScheduleResourceReservationModel.resource_type == "MACHINE",
                )
            )
        ).all()
        calendars = (
            await session.scalars(
                select(ResourceCalendarModel).where(
                    ResourceCalendarModel.tenant_id == tenant_id,
                    ResourceCalendarModel.resource_type == "MACHINE",
                    ResourceCalendarModel.calendar_type.in_(("MAINTENANCE", "STOP", "HOLIDAY")),
                )
            )
        ).all()
        now = datetime.now(timezone.utc)
        tenant_name = batch_rows[0]["tenant_name"]
        snapshot = ScheduleSnapshotModel(
            tenant_id=tenant_id,
            tenant_name=tenant_name,
            snapshot_no=f"SNAP-{now:%Y%m%d%H%M%S}-{uuid4().hex[:6]}",
            snapshot_at=now,
            data_watermark=data.data_watermark,
            status="READY",
            source_summary={"ready_batch_count": len(batch_rows), "available_machine_count": len(machines)},
            created_time=now,
            created_id=operator_id,
        )
        session.add(snapshot)
        await session.flush()
        plan = SchedulePlanModel(
            tenant_id=tenant_id,
            tenant_name=tenant_name,
            plan_no=f"TRIAL-{now:%Y%m%d%H%M%S}-{uuid4().hex[:6]}",
            plan_name=data.plan_name,
            snapshot_id=snapshot.id,
            status="TRIAL",
            version=1,
            solver_status="SEQUENTIAL_HEURISTIC",
            generated_at=now,
            summary={},
            created_time=now,
            updated_time=now,
            created_id=operator_id,
            updated_id=operator_id,
        )
        session.add(plan)
        await session.flush()

        generated_tasks: list[ScheduleTaskModel] = []
        warnings: list[str] = []
        for batch in batch_rows:
            operations = (
                await session.scalars(
                    select(ProcessOperationModel)
                    .where(
                        ProcessOperationModel.tenant_id == tenant_id,
                        ProcessOperationModel.route_id == batch["route_id"],
                        ProcessOperationModel.status == "ACTIVE",
                    )
                    .order_by(ProcessOperationModel.seq_no, ProcessOperationModel.id)
                )
            ).all()
            if not operations:
                warnings.append(f"批次 {batch['batch_no']} 没有启用工艺步骤")
                continue
            earliest = batch["material_ready_at"]
            for operation in operations:
                duration = cls._operation_minutes(operation, Decimal(str(batch["quantity"])))
                candidates = []
                for machine in machines:
                    window = cls._find_available_window(machine, earliest, duration, task_windows + generated_tasks, reservations, calendars)
                    if window:
                        candidates.append((window[0], machine.priority_no or 999999, machine, window))
                if not candidates:
                    warnings.append(f"批次 {batch['batch_no']} 的工序 {operation.seq_no} 没有可用设备时间窗")
                    break
                _, _, machine, (start_at, end_at) = min(candidates, key=lambda item: (item[0], item[1], item[2].id))
                task = ScheduleTaskModel(
                    tenant_id=tenant_id,
                    tenant_name=tenant_name,
                    task_no=f"{plan.plan_no}-T{len(generated_tasks) + 1:04d}",
                    plan_id=plan.id,
                    batch_id=batch["id"],
                    process_operation_id=operation.id,
                    machine_id=machine.id,
                    start_at=start_at,
                    end_at=end_at,
                    status="PLANNED",
                    lock_state="UNLOCKED",
                    sequence_no=operation.seq_no,
                    created_time=now,
                    updated_time=now,
                    created_id=operator_id,
                    updated_id=operator_id,
                    version=1,
                )
                session.add(task)
                generated_tasks.append(task)
                earliest = end_at + timedelta(minutes=operation.min_transfer_minutes or 0)
        if not generated_tasks:
            raise CustomException(msg="没有生成任务：请检查批次工艺和设备数据", status_code=400)
        await session.flush()
        total_minutes = sum((task.end_at - task.start_at).total_seconds() / 60 for task in generated_tasks)
        plan.summary = {
            "generated_task_count": len(generated_tasks),
            "warning_count": len(warnings),
            "warnings": warnings,
            "resource_reservation": "TRIAL does not reserve resources",
        }
        plan.objective_value = Decimal(str(total_minutes))
        session.add_all([
            SchedulePlanMetricModel(tenant_id=tenant_id, plan_id=plan.id, metric_code="TASK_COUNT", metric_name="试排任务数", metric_value=Decimal(len(generated_tasks)), metric_unit="个", created_time=now),
            SchedulePlanMetricModel(tenant_id=tenant_id, plan_id=plan.id, metric_code="TOTAL_MINUTES", metric_name="计划工时", metric_value=Decimal(str(total_minutes)), metric_unit="分钟", created_time=now),
        ])
        await session.flush()
        return await cls._plan_out(session, plan)

    @classmethod
    async def confirm_plan(
        cls,
        session: AsyncSession,
        tenant_id: str,
        plan_id: int,
        data: ScheduleConfirmSchema,
        operator_id: int | None,
    ) -> dict:
        plan = await cls._get_plan(session, tenant_id, plan_id)
        if plan.status not in {"DRAFT", "TRIAL"}:
            raise CustomException(msg="当前排产方案不能重复确认", status_code=400)
        task_count = await session.scalar(
            select(ScheduleTaskModel.id)
            .where(ScheduleTaskModel.tenant_id == tenant_id, ScheduleTaskModel.plan_id == plan_id)
            .limit(1)
        )
        if task_count is None:
            raise CustomException(msg="排产方案没有任务，不能确认", status_code=400)
        now = datetime.now(timezone.utc)
        plan.status = "CONFIRMED"
        plan.confirmed_at = now
        plan.confirmed_by = operator_id
        plan.updated_time = now
        plan.version = (plan.version or 0) + 1
        await session.flush()
        return await cls._plan_out(session, plan)

    @classmethod
    async def _set_task_lock(
        cls,
        session: AsyncSession,
        tenant_id: str,
        task_id: int,
        action: str,
        data: ScheduleLockSchema,
        operator_id: int | None,
    ) -> dict:
        task = await cls._get_task(session, tenant_id, task_id)
        if action == "LOCK" and task.lock_state == "LOCKED":
            raise CustomException(msg="排产任务已经锁定", status_code=400)
        if action == "UNLOCK" and task.lock_state != "LOCKED":
            raise CustomException(msg="排产任务当前未锁定", status_code=400)
        reservations = (
            await session.scalars(
                select(ScheduleResourceReservationModel).where(
                    ScheduleResourceReservationModel.tenant_id == tenant_id,
                    ScheduleResourceReservationModel.status == "HELD",
                    ScheduleResourceReservationModel.resource_type == "MACHINE",
                )
            )
        ).all()
        machines = []
        calendars = []
        if action == "LOCK":
            if task.machine_id is None:
                raise CustomException(msg="任务未分配设备，不能锁定", status_code=400)
            machine = await session.scalar(select(MachineModel).where(MachineModel.id == task.machine_id, MachineModel.tenant_id == tenant_id))
            if machine is None or machine.status != "AVAILABLE":
                raise CustomException(msg="任务设备不可用，不能锁定", status_code=400)
            machines = [machine]
            calendars = (
                await session.scalars(
                    select(ResourceCalendarModel).where(
                        ResourceCalendarModel.tenant_id == tenant_id,
                        ResourceCalendarModel.resource_type == "MACHINE",
                        ResourceCalendarModel.calendar_type.in_(("MAINTENANCE", "STOP", "HOLIDAY")),
                    )
                )
            ).all()
            locked_tasks = (
                await session.scalars(
                    select(ScheduleTaskModel).where(
                        ScheduleTaskModel.tenant_id == tenant_id,
                        ScheduleTaskModel.lock_state == "LOCKED",
                    )
                )
            ).all()
            if cls._has_resource_conflict(machine, task.start_at, task.end_at, locked_tasks, reservations, calendars, task.id):
                raise CustomException(msg="设备时间窗存在锁定占用或停机冲突，不能锁定", status_code=400)
        now = datetime.now(timezone.utc)
        event = ScheduleLockEventModel(
            tenant_id=tenant_id,
            tenant_name=task.tenant_name,
            event_no=f"{action}-{now:%Y%m%d%H%M%S}-{uuid4().hex[:8]}",
            batch_id=task.batch_id,
            plan_id=task.plan_id,
            action=action,
            reason_code="MANUAL",
            reason_text=data.reason,
            operated_by=operator_id,
            operated_at=now,
            created_time=now,
        )
        session.add(event)
        await session.flush()
        if action == "LOCK":
            machine = machines[0]
            session.add(
                ScheduleResourceReservationModel(
                    tenant_id=tenant_id,
                    task_id=task.id,
                    resource_type="MACHINE",
                    resource_code=machine.machine_code,
                    reserved_from=task.start_at,
                    reserved_to=task.end_at,
                    status="HELD",
                )
            )
            task.lock_state = "LOCKED"
        else:
            task.lock_state = "UNLOCKED"
            for reservation in reservations:
                if reservation.task_id == task.id:
                    reservation.status = "RELEASED"
        task.updated_time = now
        task.version = (task.version or 0) + 1
        await session.flush()
        return cls._task_out(task)

    @classmethod
    async def lock_task(cls, session: AsyncSession, tenant_id: str, task_id: int, data: ScheduleLockSchema, operator_id: int | None) -> dict:
        return await cls._set_task_lock(session, tenant_id, task_id, "LOCK", data, operator_id)

    @classmethod
    async def unlock_task(cls, session: AsyncSession, tenant_id: str, task_id: int, data: ScheduleLockSchema, operator_id: int | None) -> dict:
        return await cls._set_task_lock(session, tenant_id, task_id, "UNLOCK", data, operator_id)

    @classmethod
    async def adjust_task(
        cls,
        session: AsyncSession,
        tenant_id: str,
        task_id: int,
        data: ScheduleAdjustSchema,
        operator_id: int | None,
    ) -> dict:
        task = await cls._get_task(session, tenant_id, task_id)
        if task.lock_state == "LOCKED":
            raise CustomException(msg="已锁定的排产任务不能直接调整", status_code=400)
        before = cls._task_audit_value(task)
        if data.machine_id is not None:
            task.machine_id = data.machine_id
        if data.start_at is not None:
            task.start_at = data.start_at
        if data.end_at is not None:
            task.end_at = data.end_at
        # The final time window may combine an existing value with a new request value.
        # 因此不能只依赖 schema 中“同时传入两个时间”的校验。
        if task.start_at is not None and task.end_at is not None and task.end_at <= task.start_at:
            raise CustomException(msg="排产任务结束时间必须晚于开始时间", status_code=400)
        if task.machine_id is None:
            raise CustomException(msg="任务未分配设备，不能调整", status_code=400)
        machine = await session.scalar(select(MachineModel).where(MachineModel.id == task.machine_id, MachineModel.tenant_id == tenant_id))
        if machine is None or machine.status != "AVAILABLE":
            raise CustomException(msg="目标设备不可用，不能调整", status_code=400)
        locked_tasks = (
            await session.scalars(
                select(ScheduleTaskModel).where(
                    ScheduleTaskModel.tenant_id == tenant_id,
                    ScheduleTaskModel.lock_state == "LOCKED",
                )
            )
        ).all()
        reservations = (
            await session.scalars(
                select(ScheduleResourceReservationModel).where(
                    ScheduleResourceReservationModel.tenant_id == tenant_id,
                    ScheduleResourceReservationModel.status == "HELD",
                    ScheduleResourceReservationModel.resource_type == "MACHINE",
                )
            )
        ).all()
        calendars = (
            await session.scalars(
                select(ResourceCalendarModel).where(
                    ResourceCalendarModel.tenant_id == tenant_id,
                    ResourceCalendarModel.resource_type == "MACHINE",
                    ResourceCalendarModel.calendar_type.in_(("MAINTENANCE", "STOP", "HOLIDAY")),
                )
            )
        ).all()
        if cls._has_resource_conflict(machine, task.start_at, task.end_at, locked_tasks, reservations, calendars, task.id):
            raise CustomException(msg="调整后的设备时间窗与锁定占用或停机日历冲突", status_code=400)
        now = datetime.now(timezone.utc)
        task.updated_time = now
        task.version = (task.version or 0) + 1
        after = cls._task_audit_value(task)
        session.add(
            ScheduleChangeAuditModel(
                tenant_id=tenant_id,
                tenant_name=task.tenant_name,
                plan_id=task.plan_id,
                task_id=task.id,
                change_type="TASK_ADJUST",
                before_json=before,
                after_json=after,
                reason_text=data.reason,
                operated_by=operator_id,
                operated_at=now,
                created_time=now,
            )
        )
        await session.flush()
        return after

    @staticmethod
    def _as_utc(value: datetime | None, fallback: datetime) -> datetime:
        """统一时间时区，避免数据库时间和前端 ISO 时间比较时报错。"""
        if value is None:
            return fallback
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @staticmethod
    def _window_minutes(start_at: datetime, end_at: datetime, from_at: datetime, to_at: datetime) -> int:
        """计算两个时间窗口的交集分钟数。"""
        start = max(start_at, from_at)
        end = min(end_at, to_at)
        return max(0, int((end - start).total_seconds() // 60))

    @classmethod
    async def analyze_insert(
        cls,
        session: AsyncSession,
        tenant_id: str,
        data,
    ) -> dict:
        """在内存中模拟插单，返回建议窗口，不创建方案、任务或资源占用。"""
        batch = (
            await session.execute(
                text(
                    """
                    SELECT id, tenant_name, batch_no, route_id, quantity, material_ready_at
                    FROM public.xinlan_production_batch
                    WHERE tenant_id = :tenant_id AND id = :batch_id
                    """
                ),
                {"tenant_id": tenant_id, "batch_id": data.batch_id},
            )
        ).mappings().first()
        if batch is None:
            raise CustomException(msg="生产批次不存在", status_code=404)

        now = datetime.now(timezone.utc)
        earliest = cls._as_utc(data.earliest_start, cls._as_utc(batch["material_ready_at"], now))
        quantity = Decimal(str(data.quantity if data.quantity is not None else batch["quantity"]))
        due_at = cls._as_utc(data.due_at, earliest + timedelta(days=14))
        operations = (
            await session.scalars(
                select(ProcessOperationModel)
                .where(
                    ProcessOperationModel.tenant_id == tenant_id,
                    ProcessOperationModel.route_id == batch["route_id"],
                    ProcessOperationModel.status == "ACTIVE",
                )
                .order_by(ProcessOperationModel.seq_no, ProcessOperationModel.id)
            )
        ).all()
        if not operations:
            raise CustomException(msg="生产批次没有可用工艺步骤", status_code=400)

        machines = (
            await session.scalars(
                select(MachineModel)
                .where(MachineModel.tenant_id == tenant_id, MachineModel.status == "AVAILABLE")
                .order_by(MachineModel.priority_no, MachineModel.id)
            )
        ).all()
        task_windows = (
            await session.scalars(
                select(ScheduleTaskModel).where(
                    ScheduleTaskModel.tenant_id == tenant_id,
                    ScheduleTaskModel.status.not_in(("CANCELLED", "COMPLETED", "DONE")),
                )
            )
        ).all()
        reservations = (
            await session.scalars(
                select(ScheduleResourceReservationModel).where(
                    ScheduleResourceReservationModel.tenant_id == tenant_id,
                    ScheduleResourceReservationModel.status == "HELD",
                    ScheduleResourceReservationModel.resource_type == "MACHINE",
                )
            )
        ).all()
        calendars = (
            await session.scalars(
                select(ResourceCalendarModel).where(
                    ResourceCalendarModel.tenant_id == tenant_id,
                    ResourceCalendarModel.resource_type == "MACHINE",
                    ResourceCalendarModel.calendar_type.in_(("MAINTENANCE", "STOP", "HOLIDAY")),
                )
            )
        ).all()
        simulated: list[ScheduleTaskModel] = []
        steps: list[dict] = []
        cursor = earliest
        for operation in operations:
            duration = cls._operation_minutes(operation, quantity)
            candidates = []
            for machine in machines:
                window = cls._find_available_window(
                    machine, cursor, duration, task_windows + simulated, reservations, calendars
                )
                if window:
                    candidates.append((window[0], machine.priority_no or 999999, machine, window))
            if not candidates:
                steps.append({
                    "process_operation_id": operation.id,
                    "seq_no": operation.seq_no,
                    "status": "INFEASIBLE",
                    "reason": "没有找到满足设备、任务占用和停机日历的连续时间窗",
                })
                break
            _, _, machine, (start_at, end_at) = min(candidates, key=lambda item: (item[0], item[1], item[2].id))
            impacted = sum(
                1
                for task in task_windows
                if task.machine_id == machine.id and cls._overlaps(start_at, end_at, task.start_at, task.end_at)
            )
            steps.append({
                "process_operation_id": operation.id,
                "seq_no": operation.seq_no,
                "machine_id": machine.id,
                "machine_code": machine.machine_code,
                "start_at": start_at,
                "end_at": end_at,
                "duration_minutes": duration,
                "impacted_task_count": impacted,
                "status": "ON_TIME" if end_at <= due_at else "LATE",
            })
            simulated.append(
                # 仅作为后续工序的内存占用窗口，不会加入 session。
                type("SimulatedTask", (), {"id": -len(simulated) - 1, "machine_id": machine.id, "start_at": start_at, "end_at": end_at})()
            )
            cursor = end_at + timedelta(minutes=operation.min_transfer_minutes or 0)

        feasible = len(steps) == len(operations)
        final_end = steps[-1].get("end_at") if steps else None
        status = "INFEASIBLE" if not feasible else "ON_TIME" if final_end <= due_at else "AT_RISK"
        return {
            "batch_id": batch["id"],
            "batch_no": batch["batch_no"],
            "quantity": quantity,
            "earliest_start": earliest,
            "due_at": due_at,
            "status": status,
            "can_insert": feasible,
            "final_end_at": final_end,
            "impacted_task_count": sum(step.get("impacted_task_count", 0) for step in steps),
            "steps": steps,
            "message": "该插单可以按期完成" if status == "ON_TIME" else "存在交期或资源风险，请确认后再正式排产",
        }

    @classmethod
    async def get_machine_load(
        cls,
        session: AsyncSession,
        tenant_id: str,
        from_at: datetime | None,
        to_at: datetime | None,
    ) -> list[dict]:
        """按查询窗口实时计算设备负荷，设备无任务时也返回 0%。"""
        now = datetime.now(timezone.utc)
        window_from = cls._as_utc(from_at, now)
        window_to = cls._as_utc(to_at, window_from + timedelta(days=14))
        if window_to <= window_from:
            raise CustomException(msg="设备负荷结束时间必须晚于开始时间", status_code=400)
        machine_rows = (
            await session.execute(
                select(MachineModel, WorkshopModel)
                .outerjoin(
                    WorkshopModel,
                    (WorkshopModel.id == MachineModel.workshop_id)
                    & (WorkshopModel.tenant_id == MachineModel.tenant_id),
                )
                .where(MachineModel.tenant_id == tenant_id)
                .order_by(MachineModel.priority_no, MachineModel.id)
            )
        ).all()
        tasks = (
            await session.scalars(
                select(ScheduleTaskModel).where(
                    ScheduleTaskModel.tenant_id == tenant_id,
                    ScheduleTaskModel.machine_id.is_not(None),
                    ScheduleTaskModel.status.not_in(("CANCELLED",)),
                    ScheduleTaskModel.start_at < window_to,
                    ScheduleTaskModel.end_at > window_from,
                )
            )
        ).all()
        reservations = (
            await session.scalars(
                select(ScheduleResourceReservationModel).where(
                    ScheduleResourceReservationModel.tenant_id == tenant_id,
                    ScheduleResourceReservationModel.resource_type == "MACHINE",
                    ScheduleResourceReservationModel.status == "HELD",
                    ScheduleResourceReservationModel.reserved_from < window_to,
                    ScheduleResourceReservationModel.reserved_to > window_from,
                )
            )
        ).all()
        calendars = (
            await session.scalars(
                select(ResourceCalendarModel).where(
                    ResourceCalendarModel.tenant_id == tenant_id,
                    ResourceCalendarModel.resource_type == "MACHINE",
                    ResourceCalendarModel.calendar_type.in_(("MAINTENANCE", "STOP", "HOLIDAY")),
                    ResourceCalendarModel.start_at < window_to,
                    (ResourceCalendarModel.end_at.is_(None)) | (ResourceCalendarModel.end_at > window_from),
                )
            )
        ).all()
        result = []
        total_window_minutes = max(1, int((window_to - window_from).total_seconds() // 60))
        for machine, workshop in machine_rows:
            blocked = sum(
                cls._window_minutes(calendar.start_at, calendar.end_at or window_to, window_from, window_to)
                for calendar in calendars
                if calendar.resource_code == machine.machine_code
            )
            available = max(0, total_window_minutes - min(total_window_minutes, blocked))
            machine_tasks = [task for task in tasks if task.machine_id == machine.id]
            planned = sum(cls._window_minutes(task.start_at, task.end_at, window_from, window_to) for task in machine_tasks)
            locked_ids = {task.id for task in machine_tasks if task.lock_state == "LOCKED"}
            locked_ids.update(reservation.task_id for reservation in reservations if reservation.resource_code == machine.machine_code)
            locked = sum(
                cls._window_minutes(task.start_at, task.end_at, window_from, window_to)
                for task in machine_tasks
                if task.id in locked_ids
            )
            load_percent = round(planned / available * 100, 2) if available else (100.0 if planned else 0.0)
            risk = "STOPPED" if machine.status != "AVAILABLE" else "OVERLOAD" if load_percent > 100 else "HIGH" if load_percent >= 85 else "NORMAL"

            # 页面需要展示一个可解释的时间点：取窗口内第一个没有任务或停机日历占用的时刻。
            # 这不是“设备已经空闲”的承诺，只代表当前统计窗口内的最早可用候选时刻。
            blocked_intervals = [
                (task.start_at, task.end_at)
                for task in machine_tasks
                if task.start_at and task.end_at
            ]
            blocked_intervals.extend(
                (calendar.start_at, calendar.end_at or window_to)
                for calendar in calendars
                if calendar.resource_code == machine.machine_code and calendar.start_at
            )
            cursor = window_from
            for blocked_start, blocked_end in sorted(blocked_intervals, key=lambda item: item[0]):
                start = max(blocked_start, window_from)
                end = min(blocked_end, window_to)
                if end <= window_from or start >= window_to:
                    continue
                if start > cursor:
                    break
                if end > cursor:
                    cursor = end
            earliest_available = min(cursor, window_to)
            result.append({
                "machine_id": machine.id,
                "machine_code": machine.machine_code,
                "machine_name": machine.machine_name,
                "workshop_name": workshop.workshop_name if workshop else None,
                "machine_type": machine.machine_type or machine.machine_model,
                "status": machine.status,
                "window": {"from_at": window_from, "to_at": window_to},
                "earliest_available_at": earliest_available,
                "available_minutes": available,
                "planned_minutes": planned,
                "locked_minutes": locked,
                "load_percent": load_percent,
                "task_count": len(machine_tasks),
                "locked_task_count": sum(1 for task in machine_tasks if task.id in locked_ids),
                "risk_level": risk,
            })
        return result
