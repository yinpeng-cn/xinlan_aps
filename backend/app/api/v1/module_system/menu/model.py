from sqlalchemy import JSON, Boolean, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import ModelMixin


class MenuModel(ModelMixin):
    """
    菜单表 - 用于存储系统菜单信息

    菜单类型说明:
    - 1: 目录(一级菜单)
    - 2: 菜单(二级菜单)
    - 3: 按钮/权限(页面内按钮权限)
    - 4: 外部链接
    """

    __tablename__: str = "sys_menu"
    __table_args__: dict[str, str] = {"comment": "菜单表"}
    __loader_options__: list[str] = []

    name: Mapped[str] = mapped_column(String(50), nullable=False, comment="菜单名称")
    type: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=2,
        index=True,
        comment="菜单类型(1:目录 2:菜单 3:按钮/权限 4:链接)",
    )
    order: Mapped[int] = mapped_column(Integer, nullable=False, default=999, comment="显示排序")
    permission: Mapped[str | None] = mapped_column(
        String(100), index=True, comment="权限标识(如:module_system:user:query)"
    )
    icon: Mapped[str | None] = mapped_column(String(50), comment="菜单图标")
    route_name: Mapped[str | None] = mapped_column(String(100), comment="路由名称")
    route_path: Mapped[str | None] = mapped_column(String(200), index=True, comment="路由路径")
    component_path: Mapped[str | None] = mapped_column(String(200), comment="组件路径")
    redirect: Mapped[str | None] = mapped_column(String(200), comment="重定向地址")
    hidden: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="是否隐藏(True:隐藏 False:显示)",
    )
    keep_alive: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
        comment="是否缓存(True:是 False:否)",
    )
    always_show: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="是否始终显示(True:是 False:否)",
    )
    title: Mapped[str | None] = mapped_column(String(50), comment="菜单标题")
    params: Mapped[list[dict[str, str]] | None] = mapped_column(JSON, comment="路由参数(JSON对象)")
    affix: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="是否固定标签页(True:是 False:否)",
    )

    # 树形结构
    parent_id: Mapped[int | None] = mapped_column(
        Integer,
        default=None,
        index=True,
        comment="父菜单ID",
    )
