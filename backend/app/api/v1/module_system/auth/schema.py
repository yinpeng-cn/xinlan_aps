from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.module_system.user.model import UserModel


class AuthSchema(BaseModel):
    """权限认证模型"""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    user: UserModel | None = Field(default=None, description="用户信息")
    check_data_scope: bool = Field(default=True, description="是否检查数据权限")
    db: AsyncSession = Field(description="数据库会话")
    tenant_id: str = Field(default="1", description="当前租户ID")


class JWTPayloadSchema(BaseModel):
    """JWT载荷模型"""

    sub: str = Field(..., description="用户登录信息")
    is_refresh: bool = Field(default=False, description="是否刷新token")
    exp: datetime | int = Field(..., description="过期时间")

    @model_validator(mode="after")
    def validate_fields(self):
        if not self.sub or len(self.sub.strip()) == 0:
            raise ValueError("会话编号不能为空")
        return self


class JWTOutSchema(BaseModel):
    """JWT响应模型"""

    model_config = ConfigDict(from_attributes=True)

    access_token: str = Field(..., min_length=1, description="访问token")
    refresh_token: str = Field(..., min_length=1, description="刷新token")
    token_type: str = Field(default="Bearer", description="token类型")
    expires_in: int = Field(..., gt=0, description="过期时间(秒)")


class OnlineOutSchema(BaseModel):
    """当前在线会话载荷。"""

    model_config = ConfigDict(from_attributes=True)

    name: str = Field(..., description="用户名称")
    session_id: str = Field(..., description="会话编号")
    user_id: int = Field(..., description="用户ID")
    user_name: str = Field(..., description="用户名")
    ipaddr: str | None = Field(default=None, description="登录IP地址")
    login_location: str | None = Field(default=None, description="登录所属地")
    os: str | None = Field(default=None, description="操作系统")
    browser: str | None = Field(default=None, description="浏览器")
    login_time: datetime | None = Field(default=None, description="登录时间")
    login_type: str | None = Field(default=None, description="登录类型")


class RefreshTokenPayloadSchema(BaseModel):
    """刷新Token载荷模型"""

    refresh_token: str = Field(..., min_length=1, description="刷新token")


class LogoutPayloadSchema(BaseModel):
    """退出登录载荷模型"""

    token: str = Field(..., min_length=1, description="token")


class CaptchaOutSchema(BaseModel):
    """验证码响应模型"""

    model_config = ConfigDict(from_attributes=True)

    enable: bool = Field(default=True, description="是否启用验证码")
    key: str = Field(..., min_length=1, description="验证码唯一标识")
    img_base: str = Field(..., min_length=1, description="Base64编码的验证码图片")


class SSOLoginSchema(BaseModel):
    """SSO免验证码登录请求模型"""

    username: str = Field(..., min_length=1, description="用户名")
    password: str = Field(..., min_length=1, description="密码")
    login_type: str = Field(default="password", description="登录类型，默认password")


class UserPermissionsOutSchema(BaseModel):
    """用户权限列表响应模型"""

    username: str = Field(..., description="用户名")
    name: str = Field(..., description="用户昵称")
    permissions: list[str] = Field(default_factory=list, description="权限标识列表")
    roles: list[str] = Field(default_factory=list, description="角色名称列表")


class CheckPermissionOutSchema(BaseModel):
    """权限校验响应模型"""

    has_permission: bool = Field(..., description="是否有权限")


class LockedAccountSchema(BaseModel):
    """处于登录锁定期内的账号"""

    username: str = Field(..., description="用户名")
    locked_at: str = Field(default="", description="锁定发生时间")
    remain_seconds: int = Field(default=0, description="剩余锁定秒数")
    fail_attempts: int = Field(default=0, description="窗口内已累计失败次数")


class LoginSecurityOutSchema(BaseModel):
    """登录安全策略与当前锁定状态响应模型"""

    enabled: bool = Field(..., description="是否启用登录失败锁定")
    max_fail_attempts: int = Field(..., description="触发锁定的连续失败次数")
    lock_minutes: int = Field(..., description="锁定时长（分钟）")
    redis_available: bool = Field(..., description="Redis 是否可用（不可用时锁定不生效）")
    locked_accounts: list[LockedAccountSchema] = Field(default_factory=list, description="当前被锁定的账号")


class LoginLockReleaseOutSchema(BaseModel):
    """手动解除登录锁定结果响应模型"""

    username: str = Field(..., description="用户名")
    released: bool = Field(..., description="是否确实解除了一个锁定")
