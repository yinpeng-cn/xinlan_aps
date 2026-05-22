from sqlalchemy import JSON, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import ModelMixin, UserMixin


class PackageRegistryModel(ModelMixin, UserMixin):
    """L2 customization package registry."""

    __tablename__ = "sys_package_registry"
    __table_args__ = {"comment": "定制包注册表"}

    package_code: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    package_name: Mapped[str] = mapped_column(String(120), nullable=False)
    module_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(32), default="1.0.0")
    package_status: Mapped[str] = mapped_column(String(20), default="enabled", index=True)
    file_name: Mapped[str | None] = mapped_column(String(200), default=None)
    deployed_version: Mapped[str | None] = mapped_column(String(32), default=None)
    rollback_version: Mapped[str | None] = mapped_column(String(32), default=None)
    config_schema: Mapped[dict | None] = mapped_column(JSON, default=dict)
    runtime_config: Mapped[dict | None] = mapped_column(JSON, default=dict)
    install_order: Mapped[int] = mapped_column(Integer, default=100)
