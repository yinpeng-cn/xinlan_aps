from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import ModelMixin, TenantMixin, UserMixin


class NoticeModel(ModelMixin, UserMixin):
    """
    通知公告表
    """

    __tablename__: str = "sys_notice"
    __table_args__: dict[str, str] = {"comment": "通知公告表"}
    __loader_options__: list[str] = []

    notice_title: Mapped[str] = mapped_column(String(64), nullable=False, comment="公告标题")
    notice_type: Mapped[str] = mapped_column(
        String(1), nullable=False, comment="公告类型(1通知 2公告)"
    )
    notice_content: Mapped[str | None] = mapped_column(Text, nullable=True, comment="公告内容")


class NoticeReadModel(TenantMixin):
    """
    公告已读记录表

    按「租户 + 公告 + 用户」记录首次已读时间，复合主键天然去重。
    供消息中心展示已读/未读，避免状态只存在浏览器本地。
    """

    __tablename__: str = "sys_notice_read"
    __table_args__: dict[str, str] = {"comment": "公告已读记录表"}

    tenant_id: Mapped[str] = mapped_column(
        String(32),
        primary_key=True,
        default="1",
        nullable=False,
        index=True,
        comment="租户ID",
    )
    notice_id: Mapped[int] = mapped_column(Integer, primary_key=True, comment="公告ID")
    user_id: Mapped[int] = mapped_column(Integer, primary_key=True, comment="用户ID")
    read_time: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.now, comment="已读时间"
    )
