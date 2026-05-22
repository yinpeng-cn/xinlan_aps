from sqlalchemy import JSON, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import ModelMixin, UserMixin


class AlertEventModel(ModelMixin, UserMixin):
    """Unified alert events."""

    __tablename__ = "sys_alert_event"
    __table_args__ = {"comment": "告警事件表"}

    module_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    project_id: Mapped[int | None] = mapped_column(Integer, default=None, index=True)
    alert_code: Mapped[str | None] = mapped_column(String(64), default=None, index=True)
    alert_level: Mapped[str] = mapped_column(String(20), default="warning", index=True)
    alert_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    content: Mapped[str | None] = mapped_column(String(500), default=None)
    message: Mapped[str | None] = mapped_column(String(500), default=None)
    source: Mapped[str | None] = mapped_column(String(50), default=None)
    source_object: Mapped[str | None] = mapped_column(String(120), default=None)
    handle_status: Mapped[str] = mapped_column(String(20), default="open", index=True)
    trace_id: Mapped[str | None] = mapped_column(String(64), default=None, index=True)
    payload: Mapped[dict | None] = mapped_column(JSON, default=dict)
