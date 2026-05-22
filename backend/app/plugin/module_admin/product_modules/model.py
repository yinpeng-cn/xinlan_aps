from datetime import datetime

from sqlalchemy import JSON, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import ModelMixin, UserMixin


class ProductModuleModel(ModelMixin, UserMixin):
    """L1 product module registry."""

    __tablename__ = "sys_product_module"
    __table_args__ = {"comment": "产品模块注册表"}

    module_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    module_name: Mapped[str] = mapped_column(String(100), nullable=False)
    category: Mapped[str | None] = mapped_column(String(50), default="l1")
    api_prefix: Mapped[str | None] = mapped_column(String(200), default=None)
    frontend_module: Mapped[str | None] = mapped_column(String(200), default=None)
    entry_route: Mapped[str | None] = mapped_column(String(200), default=None)
    icon: Mapped[str | None] = mapped_column(String(50), default=None)
    version: Mapped[str | None] = mapped_column(String(32), default="1.0.0")
    module_status: Mapped[str] = mapped_column(String(20), default="enabled", index=True)
    owner_team: Mapped[str | None] = mapped_column(String(100), default=None)
    config: Mapped[dict | None] = mapped_column(JSON, default=dict)


class ProjectInstanceModel(ModelMixin, UserMixin):
    """Tenant project/workspace for a product module."""

    __tablename__ = "sys_project_instance"
    __table_args__ = {"comment": "产品项目实例表"}

    project_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    project_name: Mapped[str] = mapped_column(String(100), nullable=False)
    module_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    owner_dept_id: Mapped[int | None] = mapped_column(Integer, default=None, index=True)
    business_status: Mapped[str] = mapped_column(String(20), default="running", index=True)
    quota_config: Mapped[dict | None] = mapped_column(JSON, default=dict)
    started_time: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    ended_time: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    remark: Mapped[str | None] = mapped_column(Text, default=None)


class TenantModuleAuthModel(ModelMixin, UserMixin):
    """Tenant authorization for a product module."""

    __tablename__ = "sys_tenant_module_auth"
    __table_args__ = {"comment": "租户产品模块授权表"}

    module_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    auth_status: Mapped[str] = mapped_column(String(20), default="enabled", index=True)
    menu_root: Mapped[str | None] = mapped_column(String(200), default=None)
    quota_config: Mapped[dict | None] = mapped_column(JSON, default=dict)
    expire_time: Mapped[datetime | None] = mapped_column(DateTime, default=None)
