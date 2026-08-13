from typing import TYPE_CHECKING

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import ModelMixin


class DeptModel(ModelMixin):
    """
    部门模型
    """

    __tablename__: str = "sys_dept"
    __table_args__: dict[str, str] = {"comment": "部门表"}
    __loader_options__: list[str] = []

    name: Mapped[str] = mapped_column(String(64), nullable=False, index=True, comment="部门名称")
    order: Mapped[int] = mapped_column(Integer, nullable=False, default=999, comment="显示排序")
    code: Mapped[str | None] = mapped_column(
        String(16), nullable=True, index=True, comment="部门编码"
    )
    leader: Mapped[str | None] = mapped_column(String(32), default=None, comment="部门负责人")
    phone: Mapped[str | None] = mapped_column(String(11), default=None, comment="手机")
    email: Mapped[str | None] = mapped_column(String(64), default=None, comment="邮箱")

    # 树形结构字段
    parent_id: Mapped[int | None] = mapped_column(
        Integer,
        default=None,
        index=True,
        comment="父级部门ID",
    )
