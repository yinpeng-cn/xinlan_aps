from sqlalchemy import JSON, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import ModelMixin


class PlatformAuditLogModel(ModelMixin):
    """Unified platform/product audit log."""

    __tablename__ = "sys_platform_audit_log"
    __table_args__ = {"comment": "产品化平台审计日志表"}

    module_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    project_id: Mapped[int | None] = mapped_column(Integer, default=None, index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, default=None, index=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    object_type: Mapped[str | None] = mapped_column(String(80), default=None)
    object_id: Mapped[str | None] = mapped_column(String(100), default=None)
    result: Mapped[str] = mapped_column(String(20), default="success", index=True)
    trace_id: Mapped[str | None] = mapped_column(String(64), default=None, index=True)
    client_ip: Mapped[str | None] = mapped_column(String(64), default=None)
    duration_ms: Mapped[int | None] = mapped_column(Integer, default=None)
    detail: Mapped[dict | None] = mapped_column(JSON, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, default=None)
