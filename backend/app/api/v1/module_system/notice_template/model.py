from sqlalchemy import Boolean, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import ModelMixin


class NoticeTemplateModel(ModelMixin):
    """
    通知模板表
    """

    __tablename__: str = "sys_notice_template"
    __table_args__: dict[str, str] = {"comment": "通知模板表"}
    __loader_options__: list[str] = []

    name: Mapped[str] = mapped_column(String(64), nullable=False, comment="模板名称(key)")
    type: Mapped[str] = mapped_column(String(16), nullable=False, default="email", comment="模板类型(email:邮箱 sms:短信 general:通用)")
    title: Mapped[str] = mapped_column(String(128), nullable=False, default="", comment="模板标题/主题")
    content: Mapped[str | None] = mapped_column(Text, nullable=True, comment="模板内容(支持{{variable}}变量替换)")
    description: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="描述")

    # ---- SMTP配置（仅type=email时使用） ----
    smtp_host: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="SMTP服务器地址")
    smtp_port: Mapped[int | None] = mapped_column(Integer, nullable=True, default=465, comment="SMTP服务器端口")
    smtp_sender: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="发件人邮箱")
    smtp_passcode: Mapped[str | None] = mapped_column(String(128), nullable=True, comment="发件人授权码")
    smtp_ssl: Mapped[bool | None] = mapped_column(Boolean, nullable=True, default=True, comment="是否使用SSL")

    # ---- 阿里云短信配置（仅type=sms时使用） ----
    sms_access_key_id: Mapped[str | None] = mapped_column(String(128), nullable=True, comment="阿里云AccessKey ID")
    sms_access_key_secret: Mapped[str | None] = mapped_column(String(128), nullable=True, comment="阿里云AccessKey Secret")
    sms_sign_name: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="短信签名名称")
    sms_template_code: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="阿里云短信模板CODE")
