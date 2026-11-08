from typing import TYPE_CHECKING

from sqlalchemy import Integer, String, and_
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base_model import MappedBase, ModelMixin, TenantMixin

if TYPE_CHECKING:
    from app.api.v1.module_system.dept.model import DeptModel
    from app.api.v1.module_system.menu.model import MenuModel


class RoleMenusModel(TenantMixin):
    """
    角色菜单关联表

    定义角色与菜单的多对多关系，用于权限控制
    主键包含 tenant_id，支持同一角色被多租户独立配置
    """

    __tablename__: str = "sys_role_menus"
    __table_args__: dict[str, str] = {"comment": "角色菜单关联表"}

    tenant_id: Mapped[str] = mapped_column(
        String(32),
        primary_key=True,
        default="1",
        nullable=False,
        index=True,
        comment="租户ID",
    )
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
    主键包含 tenant_id，支持同一角色被多租户独立配置
    """

    __tablename__: str = "sys_role_depts"
    __table_args__: dict[str, str] = {"comment": "角色部门关联表"}

    tenant_id: Mapped[str] = mapped_column(
        String(32),
        primary_key=True,
        default="1",
        nullable=False,
        index=True,
        comment="租户ID",
    )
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

    name: Mapped[str] = mapped_column(String(64), nullable=False, index=True, comment="角色名称")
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
    # 注意：primaryjoin 必须加上 tenant_id 过滤，确保只加载角色自身租户的菜单关联
    # 否则 set_user_roles_crud 创建的其他租户菜单记录会被错误加载
    menus: Mapped[list["MenuModel"]] = relationship(
        secondary="sys_role_menus",
        primaryjoin="and_(RoleModel.id == RoleMenusModel.role_id, RoleMenusModel.tenant_id == RoleModel.tenant_id)",
        secondaryjoin="RoleMenusModel.menu_id == MenuModel.id",
        viewonly=True,
        lazy="selectin",
    )

    # 多对多关联：角色 <-> 部门（通过 sys_role_depts 关联表，用于自定义数据权限）
    depts: Mapped[list["DeptModel"]] = relationship(
        secondary="sys_role_depts",
        primaryjoin="and_(RoleModel.id == RoleDeptsModel.role_id, RoleDeptsModel.tenant_id == RoleModel.tenant_id)",
        secondaryjoin="RoleDeptsModel.dept_id == DeptModel.id",
        viewonly=True,
        lazy="selectin",
    )
