from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import CustomException
from app.plugin.module_xinlan.equipment.model import ScheduleTaskModel

from .model import (
    ScheduleChangeAuditModel,
    ScheduleLockEventModel,
    SchedulePlanMetricModel,
    SchedulePlanModel,
)
from .schema import ScheduleAdjustSchema, ScheduleConfirmSchema, ScheduleLockSchema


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
        now = datetime.now(timezone.utc)
        task.lock_state = "LOCKED" if action == "LOCK" else "UNLOCKED"
        task.updated_time = now
        task.version = (task.version or 0) + 1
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
