from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import ModelMixin


class OauthClientModel(ModelMixin):
    """
    OAuth2 客户端注册表
    记录所有允许接入统一登录的第三方应用
    """

    __tablename__: str = "sys_oauth_client"
    __table_args__: dict[str, str] = {"comment": "OAuth2客户端注册表"}
    __loader_options__: list[str] = []

    client_id: Mapped[str] = mapped_column(
        String(64), nullable=False, unique=True, index=True, comment="客户端ID"
    )
    client_secret: Mapped[str] = mapped_column(
        String(128), nullable=False, comment="客户端密钥(BCrypt加密)"
    )
    name: Mapped[str] = mapped_column(
        String(64), nullable=False, comment="应用名称"
    )
    redirect_uris: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="允许的回调地址(JSON数组)"
    )
    granted_scopes: Mapped[str | None] = mapped_column(
        String(255), nullable=True, default="openid,profile",
        comment="授权范围(逗号分隔)"
    )
    expires_time: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, default=None, comment="访问到期时间(NULL表示永不过期)"
    )
    deleted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, comment="逻辑删除(0:未删除 1:已删除)"
    )
