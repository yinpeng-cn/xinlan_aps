from typing import TYPE_CHECKING

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base_model import MappedBase, ModelMixin, TenantMixin

if TYPE_CHECKING:
    from app.api.v1.module_system.dept.model import DeptModel
    from app.api.v1.module_system.menu.model import MenuModel


class RoleMenusModel(TenantMixin):
    """
    角色菜单关联表

    定义角色与菜单的多对多关系，用于权限控制
    """

    __tablename__: str = "sys_role_menus"
    __table_args__: dict[str, str] = {"comment": "角色菜单关联表"}

    role_id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        comment="角色ID",
    )
    menu_id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        comment="菜单ID",
    )


class RoleDeptsModel(TenantMixin):
    """
    角色部门关联表

    定义角色与部门的多对多关系，用于数据权限控制
    仅当角色的data_scope=5(自定义数据权限)时使用此表
    """

    __tablename__: str = "sys_role_depts"
    __table_args__: dict[str, str] = {"comment": "角色部门关联表"}

    role_id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        comment="角色ID",
    )
    dept_id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        comment="部门ID",
    )


class RoleModel(ModelMixin):
    """
    角色模型
    """

    __tablename__: str = "sys_role"
    __table_args__: dict[str, str] = {"comment": "角色表"}
    __loader_options__: list[str] = ["menus", "depts"]

    name: Mapped[str] = mapped_column(String(64), nullable=False, comment="角色名称")
    code: Mapped[str | None] = mapped_column(
        String(16), nullable=True, index=True, comment="角色编码"
    )
    order: Mapped[int] = mapped_column(Integer, nullable=False, default=999, comment="显示排序")
    # 数据权限范围
    data_scope: Mapped[int] = mapped_column(
        Integer,
        default=1,
        nullable=False,
        comment="数据权限范围(1:仅本人 2:本部门 3:本部门及以下 4:全部 5:自定义 6:本租户)",
    )

    # 多对多关联：角色 <-> 菜单（通过 sys_role_menus 关联表）
    menus: Mapped[list["MenuModel"]] = relationship(
        secondary="sys_role_menus",
        primaryjoin="RoleModel.id == RoleMenusModel.role_id",
        secondaryjoin="RoleMenusModel.menu_id == MenuModel.id",
        viewonly=True,
        lazy="selectin",
    )

    # 多对多关联：角色 <-> 部门（通过 sys_role_depts 关联表，用于自定义数据权限）
    depts: Mapped[list["DeptModel"]] = relationship(
        secondary="sys_role_depts",
        primaryjoin="RoleModel.id == RoleDeptsModel.role_id",
        secondaryjoin="RoleDeptsModel.dept_id == DeptModel.id",
        viewonly=True,
        lazy="selectin",
    )
