from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field

from app.core.base_schema import BaseSchema
from app.core.validator import DateTimeStr


class NoticeTemplateCreateSchema(BaseModel):
    """通知模板创建模型"""

    name: str = Field(..., max_length=64, description="模板名称(key)")
    type: str = Field(default="email", max_length=16, description="模板类型(email:邮箱 sms:短信 general:通用)")
    title: str = Field(default="", max_length=128, description="模板标题/主题")
    content: str | None = Field(default=None, description="模板内容(支持{{variable}}变量替换)")
    status: str = Field(default="0", description="状态(0:启用 1:停用)")
    description: str | None = Field(default=None, max_length=255, description="描述")
    # SMTP配置（仅type=email时使用）
    smtp_host: str | None = Field(default=None, max_length=64, description="SMTP服务器地址")
    smtp_port: int | None = Field(default=465, description="SMTP服务器端口")
    smtp_sender: str | None = Field(default=None, max_length=64, description="发件人邮箱")
    smtp_passcode: str | None = Field(default=None, max_length=128, description="发件人授权码")
    smtp_ssl: bool | None = Field(default=True, description="是否使用SSL")
    # 阿里云短信配置（仅type=sms时使用）
    sms_access_key_id: str | None = Field(default=None, max_length=128, description="阿里云AccessKey ID")
    sms_access_key_secret: str | None = Field(default=None, max_length=128, description="阿里云AccessKey Secret")
    sms_sign_name: str | None = Field(default=None, max_length=64, description="短信签名名称")
    sms_template_code: str | None = Field(default=None, max_length=64, description="阿里云短信模板CODE")


class NoticeTemplateUpdateSchema(NoticeTemplateCreateSchema):
    """通知模板更新模型"""


class NoticeTemplateOutSchema(NoticeTemplateCreateSchema, BaseSchema):
    """通知模板响应模型"""

    model_config = ConfigDict(from_attributes=True)


class SendTestEmailSchema(BaseModel):
    """发送测试邮件模型"""

    to_emails: list[str] = Field(..., min_length=1, description="收件人邮箱列表")
    variables: dict[str, str | int] | None = Field(default=None, description="模板变量，如: {\"username\":\"张三\", \"code\":\"123456\"}")


class SendTestSmsSchema(BaseModel):
    """发送测试短信模型"""

    phone_numbers: list[str] = Field(..., min_length=1, description="收件人手机号列表")
    variables: dict[str, str | int] | None = Field(default=None, description="模板变量，如: {\"code\":\"123456\"}")


class NoticeTemplateQueryParam:
    """通知模板查询参数"""

    def __init__(
        self,
        name: str | None = Query(None, description="模板名称"),
        type: str | None = Query(None, description="模板类型"),
        status: str | None = Query(None, description="是否启用"),
        description: str | None = Query(None, description="描述"),
        created_time: list[DateTimeStr] | None = Query(
            None,
            description="创建时间范围",
            examples=["2025-01-01 00:00:00", "2025-12-31 23:59:59"],
        ),
    ) -> None:
        # 模糊查询字段
        self.name = ("like", name)
        self.description = ("like", description) if description else None
        # 精确查询字段
        if type:
            self.type = ("eq", type)
        if status:
            self.status = ("eq", status)
        # 时间范围查询
        if created_time and len(created_time) == 2:
            self.created_time = ("between", (created_time[0], created_time[1]))
