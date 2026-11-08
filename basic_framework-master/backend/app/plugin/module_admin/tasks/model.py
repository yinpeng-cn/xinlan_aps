from sqlalchemy import JSON, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import ModelMixin, UserMixin


class AsyncTaskModel(ModelMixin, UserMixin):
    """Unified async task center."""

    __tablename__ = "sys_async_task"
    __table_args__ = {"comment": "统一异步任务表"}

    task_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    module_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    project_id: Mapped[int | None] = mapped_column(Integer, default=None, index=True)
    task_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    task_name: Mapped[str] = mapped_column(String(120), nullable=False)
    task_status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    trace_id: Mapped[str | None] = mapped_column(String(64), default=None, index=True)
    request_payload: Mapped[dict | None] = mapped_column(JSON, default=dict)
    result_payload: Mapped[dict | None] = mapped_column(JSON, default=dict)
    failure_reason: Mapped[str | None] = mapped_column(Text, default=None)
