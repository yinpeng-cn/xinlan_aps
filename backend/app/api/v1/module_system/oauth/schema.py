from app.core.validator import DateTimeStr

from pydantic import BaseModel, ConfigDict, Field


class OauthClientCreateSchema(BaseModel):
    """创建OAuth客户端请求"""
    name: str = Field(..., min_length=1, max_length=64, description="应用名称")
    redirect_uris: list[str] = Field(default=[], description="允许的回调地址列表")
    granted_scopes: str = Field(default="openid,profile", description="授权范围")
    description: str | None = Field(default=None, description="备注")
    tenant_id: str | None = Field(default=None, description="租户ID（不传则使用当前用户租户）")
    expires_time: str | None = Field(default=None, description="访问到期时间(ISO格式，不传表示永不过期)")


class OauthClientUpdateSchema(BaseModel):
    """更新OAuth客户端请求"""
    name: str | None = Field(default=None, max_length=64, description="应用名称")
    redirect_uris: list[str] | None = Field(default=None, description="允许的回调地址列表")
    granted_scopes: str | None = Field(default=None, description="授权范围")
    description: str | None = Field(default=None, description="备注")
    expires_time: str | None = Field(default=None, description="访问到期时间(ISO格式，传null表示永不过期)")


class OauthClientOutSchema(BaseModel):
    """OAuth客户端响应"""
    model_config = ConfigDict(from_attributes=True)
    id: int
    client_id: str
    client_secret: str | None = None
    name: str
    redirect_uris: str | None = None
    granted_scopes: str | None = None
    expires_time: DateTimeStr | None = None
    status: str
    description: str | None = None
    created_time: DateTimeStr | None = None
    tenant_id: str | None = None


class OauthClientDetailSchema(BaseModel):
    """OAuth客户端详情响应"""
    model_config = ConfigDict(from_attributes=True)
    id: int
    client_id: str
    client_secret: str | None = None
    name: str
    redirect_uris: str | None = None
    redirect_uris_parsed: list[str] | None = None
    granted_scopes: str | None = None
    expires_time: DateTimeStr | None = None
    status: str
    description: str | None = None
    created_time: DateTimeStr | None = None
    updated_time: DateTimeStr | None = None
    tenant_id: str | None = None


class OauthAuthorizeReq(BaseModel):
    """授权请求参数（来自外部系统重定向）"""
    client_id: str = Field(..., description="客户端ID")
    redirect_uri: str = Field(..., description="回调地址")
    response_type: str = Field(default="code", pattern="^code$", description="响应类型")
    scope: str = Field(default="openid,profile", description="授权范围")
    state: str = Field(default="", description="防CSRF状态码")
    code_challenge: str | None = Field(default=None, description="PKCE code_challenge")
    code_challenge_method: str | None = Field(default=None, pattern="^(S256|plain)$", description="PKCE挑战方法")


class OauthTokenReq(BaseModel):
    """换取token请求"""
    grant_type: str = Field(default="authorization_code", pattern="^(authorization_code|refresh_token)$", description="授权类型")
    code: str | None = Field(default=None, description="授权码(authorization_code必填)")
    code_verifier: str | None = Field(default=None, description="PKCE code_verifier")
    refresh_token: str | None = Field(default=None, description="刷新token(refresh_token必填)")
    client_id: str = Field(..., description="客户端ID")
    client_secret: str = Field(..., description="客户端密钥")


class OauthTokenResp(BaseModel):
    """token响应"""
    access_token: str
    refresh_token: str
    token_type: str = "Bearer"
    expires_in: int
    scope: str | None = None


class OauthUserInfoResp(BaseModel):
    """用户信息响应（兼容OpenID Connect UserInfo）"""
    sub: str
    name: str
    username: str
    preferred_username: str | None = None
    tenant_id: str
    email: str | None = None
    email_verified: bool | None = None
    scope: str | None = None


class OauthRevokeReq(BaseModel):
    """token撤销请求"""
    token: str = Field(..., description="要撤销的access_token或refresh_token")
    token_type_hint: str | None = Field(default=None, pattern="^(access_token|refresh_token)$", description="token类型提示")
    client_id: str = Field(..., description="客户端ID")
    client_secret: str = Field(..., description="客户端密钥")
