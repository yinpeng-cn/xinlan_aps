from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base_model import MappedBase, ModelMixin, TenantMixin, UserMixin


class UserRolesModel(TenantMixin):
    """
    用户角色关联表

    定义用户与角色的多对多关系
    主键包含 tenant_id，支持同一用户/角色被多租户独立配置
    """

    __tablename__: str = "sys_user_roles"
    __table_args__: dict[str, str] = {"comment": "用户角色关联表"}

    tenant_id: Mapped[str] = mapped_column(
        String(32),
        primary_key=True,
        default="1",
        nullable=False,
        index=True,
        comment="租户ID",
    )
    user_id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        comment="用户ID",
    )
    role_id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        comment="角色ID",
    )


class UserPositionsModel(TenantMixin):
    """
    用户岗位关联表

    定义用户与岗位的多对多关系
    主键包含 tenant_id，支持同一用户/岗位被多租户独立配置
    """

    __tablename__: str = "sys_user_positions"
    __table_args__: dict[str, str] = {"comment": "用户岗位关联表"}

    tenant_id: Mapped[str] = mapped_column(
        String(32),
        primary_key=True,
        default="1",
        nullable=False,
        index=True,
        comment="租户ID",
    )
    user_id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        comment="用户ID",
    )
    position_id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        comment="岗位ID",
    )


class UserModel(ModelMixin, UserMixin):
    """
    用户模型
    """

    __tablename__: str = "sys_user"
    __table_args__: dict[str, str] = {"comment": "用户表"}
    __loader_options__: list[str] = ["roles", "positions"]

    # 多对多关联：用户 <-> 角色（通过 sys_user_roles 关联表）
    roles: Mapped[list["RoleModel"]] = relationship(
        secondary="sys_user_roles",
        primaryjoin="UserModel.id == UserRolesModel.user_id",
        secondaryjoin="UserRolesModel.role_id == RoleModel.id",
        viewonly=True,
        lazy="selectin",
    )

    # 多对多关联：用户 <-> 岗位（通过 sys_user_positions 关联表）
    positions: Mapped[list["PositionModel"]] = relationship(
        secondary="sys_user_positions",
        primaryjoin="UserModel.id == UserPositionsModel.user_id",
        secondaryjoin="UserPositionsModel.position_id == PositionModel.id",
        viewonly=True,
        lazy="selectin",
    )

    username: Mapped[str] = mapped_column(
        String(64), nullable=False, unique=True, comment="用户名/登录账号"
    )
    password: Mapped[str] = mapped_column(String(255), nullable=False, comment="密码哈希")
    name: Mapped[str] = mapped_column(String(32), nullable=False, comment="昵称")
    mobile: Mapped[str | None] = mapped_column(
        String(11), nullable=True, unique=True, comment="手机号"
    )
    email: Mapped[str | None] = mapped_column(
        String(64), nullable=True, unique=True, comment="邮箱"
    )
    sales_email: Mapped[str | None] = mapped_column(
        String(64), nullable=True, comment="业务员邮箱"
    )
    gender: Mapped[str | None] = mapped_column(
        String(1), default="2", nullable=True, comment="性别(0:男 1:女 2:未知)"
    )
    avatar: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="头像URL地址")
    is_superuser: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, comment="是否超管"
    )
    last_login: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, comment="最后登录时间"
    )

    gitee_login: Mapped[str | None] = mapped_column(String(32), nullable=True, comment="Gitee登录")
    github_login: Mapped[str | None] = mapped_column(
        String(32), nullable=True, comment="Github登录"
    )
    wx_login: Mapped[str | None] = mapped_column(String(32), nullable=True, comment="微信登录")
    qq_login: Mapped[str | None] = mapped_column(String(32), nullable=True, comment="QQ登录")

    # 部门ID
    dept_id: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        index=True,
        comment="部门ID",
    )
