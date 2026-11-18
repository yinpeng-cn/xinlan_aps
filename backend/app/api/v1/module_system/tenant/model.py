from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import NoUuidModelMixin


class TenantModel(NoUuidModelMixin):
    """
    租户模型
    """

    __tablename__: str = "sys_tenant"
    __table_args__: dict[str, str] = {"comment": "租户表"}
    __loader_options__: list[str] = []

    name: Mapped[str] = mapped_column(String(64), nullable=False, index=True, comment="租户名称")
    code: Mapped[str | None] = mapped_column(
        String(32), nullable=True, index=True, comment="租户编码"
    )
    order: Mapped[int] = mapped_column(Integer, nullable=False, default=999, comment="显示排序")
    contact_name: Mapped[str | None] = mapped_column(
        String(32), default=None, comment="联系人"
    )
    contact_phone: Mapped[str | None] = mapped_column(
        String(20), default=None, comment="联系电话"
    )
    email: Mapped[str | None] = mapped_column(String(64), default=None, comment="邮箱")
    sales_email: Mapped[str | None] = mapped_column(
        String(64), default=None, comment="业务员邮箱"
    )
    address: Mapped[str | None] = mapped_column(String(255), default=None, comment="地址")
