from sqlalchemy import JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import ModelMixin, UserMixin


class ExtensionPointModel(ModelMixin, UserMixin):
    """Extension points exposed by L1 modules."""

    __tablename__ = "sys_extension_point"
    __table_args__ = {"comment": "扩展点定义表"}

    point_code: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    point_name: Mapped[str] = mapped_column(String(120), nullable=False)
    module_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    contract_name: Mapped[str | None] = mapped_column(String(160), default=None)
    default_impl: Mapped[str | None] = mapped_column(String(160), default=None)
    point_status: Mapped[str] = mapped_column(String(20), default="enabled", index=True)
    fallback_policy: Mapped[str] = mapped_column(String(20), default="standard")
    input_schema: Mapped[dict | None] = mapped_column(JSON, default=dict)
    output_schema: Mapped[dict | None] = mapped_column(JSON, default=dict)


class ExtensionImplementationModel(ModelMixin, UserMixin):
    """Concrete implementation binding for an extension point."""

    __tablename__ = "sys_extension_impl"
    __table_args__ = {"comment": "扩展点实现表"}

    point_code: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    package_code: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    impl_code: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    impl_name: Mapped[str] = mapped_column(String(120), nullable=False)
    impl_class: Mapped[str] = mapped_column(String(200), nullable=False)
    impl_status: Mapped[str] = mapped_column(String(20), default="enabled", index=True)
    priority: Mapped[str] = mapped_column(String(20), default="100")
    tenant_override: Mapped[dict | None] = mapped_column(JSON, default=dict)
