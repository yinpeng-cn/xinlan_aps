from datetime import datetime

from sqlalchemy import JSON, DateTime, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import ModelMixin, UserMixin


class SchedulingWorkOrderModel(ModelMixin, UserMixin):
    __tablename__ = "sch_work_order"
    __table_args__ = {"comment": "排产工单池"}

    project_id: Mapped[int | None] = mapped_column(Integer, default=None, index=True)
    module_code: Mapped[str] = mapped_column(String(64), default="scheduling", index=True)
    work_order_no: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    product_name: Mapped[str] = mapped_column(String(120), nullable=False)
    quantity: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    unit: Mapped[str] = mapped_column(String(20), default="件")
    priority: Mapped[str] = mapped_column(String(20), default="normal", index=True)
    due_time: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    business_status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    dept_id: Mapped[int | None] = mapped_column(Integer, default=None, index=True)
    route_snapshot: Mapped[dict | None] = mapped_column(JSON, default=dict)


class SchedulingResourceModel(ModelMixin, UserMixin):
    __tablename__ = "sch_resource"
    __table_args__ = {"comment": "排产资源"}

    project_id: Mapped[int | None] = mapped_column(Integer, default=None, index=True)
    module_code: Mapped[str] = mapped_column(String(64), default="scheduling", index=True)
    resource_code: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    resource_name: Mapped[str] = mapped_column(String(120), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(20), default="machine", index=True)
    capacity: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    load_rate: Mapped[float] = mapped_column(Numeric(5, 2), default=0)
    skill_tags: Mapped[dict | None] = mapped_column(JSON, default=dict)


class SchedulingPlanBatchModel(ModelMixin, UserMixin):
    __tablename__ = "sch_plan_batch"
    __table_args__ = {"comment": "排产批次"}

    project_id: Mapped[int | None] = mapped_column(Integer, default=None, index=True)
    module_code: Mapped[str] = mapped_column(String(64), default="scheduling", index=True)
    batch_no: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    batch_name: Mapped[str] = mapped_column(String(120), nullable=False)
    plan_status: Mapped[str] = mapped_column(String(20), default="created", index=True)
    task_id: Mapped[str | None] = mapped_column(String(64), default=None, index=True)
    algorithm_profile: Mapped[dict | None] = mapped_column(JSON, default=dict)


class SchedulingGanttTaskModel(ModelMixin, UserMixin):
    __tablename__ = "sch_gantt_task"
    __table_args__ = {"comment": "排产甘特任务"}

    project_id: Mapped[int | None] = mapped_column(Integer, default=None, index=True)
    module_code: Mapped[str] = mapped_column(String(64), default="scheduling", index=True)
    batch_id: Mapped[int | None] = mapped_column(Integer, default=None, index=True)
    work_order_no: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    operation_name: Mapped[str] = mapped_column(String(120), nullable=False)
    resource_code: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    start_time: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    end_time: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    locked: Mapped[str] = mapped_column(String(10), default="0", index=True)
    task_status: Mapped[str] = mapped_column(String(20), default="planned", index=True)
