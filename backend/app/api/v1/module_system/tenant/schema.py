from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.base_schema import BaseSchema
from app.core.validator import DateTimeStr


class TenantCreateSchema(BaseModel):
    """租户创建模型"""

    name: str = Field(..., max_length=64, description="租户名称")
    code: str | None = Field(default=None, max_length=32, description="租户编码")
    order: int = Field(default=1, ge=0, description="显示顺序")
    contact_name: str | None = Field(default=None, max_length=32, description="联系人")
    contact_phone: str | None = Field(default=None, max_length=20, description="联系电话")
    email: str | None = Field(default=None, max_length=64, description="邮箱")
    sales_email: str | None = Field(default=None, max_length=64, description="业务员邮箱")
    address: str | None = Field(default=None, max_length=255, description="地址")
    status: str = Field(default="0", description="是否启用(0:启用 1:禁用)")
    description: str | None = Field(default=None, max_length=255, description="备注说明")

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str):
        if not value or len(value.strip()) == 0:
            raise ValueError("租户名称不能为空")
        value = value.replace(" ", "")
        return value

    @field_validator("code")
    @classmethod
    def validate_code(cls, value: str | None):
        if value is None:
            return value
        v = value.strip()
        if v == "":
            return None
        import re

        if not re.match(r"^[A-Za-z][A-Za-z0-9_]*$", v):
            raise ValueError("租户编码必须以字母开头，且仅包含字母/数字/下划线")
        return v


class TenantUpdateSchema(TenantCreateSchema):
    """租户更新模型"""


class TenantOutSchema(TenantCreateSchema, BaseSchema):
    """租户响应模型"""

    model_config = ConfigDict(from_attributes=True)

    tenant_id: str | None = Field(default=None, description="租户ID")


class TenantQueryParam:
    """租户管理查询参数"""

    def __init__(
        self,
        name: str | None = Query(None, description="租户名称"),
        code: str | None = Query(None, description="租户编码"),
        status: str | None = Query(None, description="租户状态(0启用 1禁用)"),
        created_time: list[DateTimeStr] | None = Query(
            None,
            description="创建时间范围",
            examples=["2025-01-01 00:00:00", "2025-12-31 23:59:59"],
        ),
        updated_time: list[DateTimeStr] | None = Query(
            None,
            description="更新时间范围",
            examples=["2025-01-01 00:00:00", "2025-12-31 23:59:59"],
        ),
    ) -> None:
        self.name = ("like", name)
        self.code = ("like", code)
        self.status = status
        if created_time and len(created_time) == 2:
            self.created_time = ("between", (created_time[0], created_time[1]))
        if updated_time and len(updated_time) == 2:
            self.updated_time = ("between", (updated_time[0], updated_time[1]))
