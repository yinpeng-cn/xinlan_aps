"""
cloud_ai Pydantic schemas - 入参出参定义

严格按规范文档第7节"统一调用接口契约"设计。
"""

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator


# =============================================================================
# 模型供应商 AiModelProvider
# =============================================================================

class ProviderCreate(BaseModel):
    provider_code: str | None = Field(None, max_length=64, description="供应商编码，未传时后端自动生成")
    provider_name: str = Field(..., max_length=128, description="供应商名称")
    provider_type: str = Field(..., max_length=32, description="供应商类型：local/cloud")
    base_url: str | None = Field(None, max_length=512, description="默认基础地址")
    auth_type: str = Field("none", max_length=32, description="认证方式：none/api_key/bearer/basic/custom")
    auth_config: dict | None = Field(None, description="认证配置JSON")
    enabled: bool = Field(True, description="是否启用")
    remark: str | None = Field(None, max_length=512, description="备注")


class ProviderUpdate(BaseModel):
    provider_name: str | None = Field(None, max_length=128)
    provider_type: str | None = Field(None, max_length=32)
    base_url: str | None = Field(None, max_length=512)
    auth_type: str | None = Field(None, max_length=32)
    auth_config: dict | None = None
    enabled: bool | None = None
    remark: str | None = Field(None, max_length=512)


class ProviderOut(BaseModel):
    provider_id: int
    provider_code: str
    provider_name: str
    provider_type: str
    base_url: str | None = None
    auth_type: str
    auth_config: dict | None = None
    enabled: bool
    remark: str | None = None
    create_time: datetime | None = None
    update_time: datetime | None = None


# =============================================================================
# 模型端点 AiModelEndpoint
# =============================================================================

class EndpointCreate(BaseModel):
    provider_id: int = Field(..., description="所属供应商ID")
    endpoint_code: str | None = Field(None, max_length=64, description="站点编码，未传时后端自动生成")
    endpoint_name: str = Field(..., max_length=128, description="端点名称")
    model_code: str | None = Field(None, max_length=128, description="模型编码，未传时后端自动生成")
    model_name: str | None = Field(None, max_length=128)
    model_version: str | None = Field(None, max_length=64)
    capability: str = Field(..., max_length=64, description="模型能力")
    invoke_url: str | None = Field(None, max_length=512)
    http_method: str = Field("POST", max_length=16)
    request_template: dict | None = None
    response_mapping: dict | None = None
    default_params: dict | None = None
    timeout_seconds: int = Field(60, ge=1, le=600)
    enabled: bool = True
    remark: str | None = Field(None, max_length=512)


class EndpointUpdate(BaseModel):
    provider_id: int | None = None
    endpoint_name: str | None = Field(None, max_length=128)
    model_code: str | None = Field(None, max_length=128)
    model_name: str | None = None
    model_version: str | None = None
    capability: str | None = Field(None, max_length=64)
    invoke_url: str | None = None
    http_method: str | None = None
    request_template: dict | None = None
    response_mapping: dict | None = None
    default_params: dict | None = None
    timeout_seconds: int | None = None
    enabled: bool | None = None
    remark: str | None = None


class EndpointOut(BaseModel):
    endpoint_id: int
    provider_id: int
    endpoint_code: str
    endpoint_name: str
    model_code: str
    model_name: str | None = None
    model_version: str | None = None
    capability: str
    invoke_url: str | None = None
    http_method: str
    request_template: dict | None = None
    response_mapping: dict | None = None
    default_params: dict | None = None
    timeout_seconds: int
    enabled: bool
    remark: str | None = None
    create_time: datetime | None = None


# =============================================================================
# 租户模型配置 AiTenantModelConfig
# =============================================================================

class TenantModelConfigCreate(BaseModel):
    tenant_id: str = Field(..., max_length=64, description="租户ID，对应sys_tenant.tenant_id")
    function_code: str | None = Field(None, max_length=64, description="功能编码，未传时后端按端点能力自动生成")
    endpoint_id: int = Field(..., description="模型端点ID")
    enabled: bool = True
    total_limit: int = Field(100, description="总次数限制（新增默认100次）")
    daily_limit: int | None = None
    monthly_limit: int | None = None
    qps_limit: int | None = None
    concurrent_limit: int | None = None
    param_override: dict | None = None
    remark: str | None = Field(None, max_length=512)


class TenantModelConfigUpdate(BaseModel):
    endpoint_id: int | None = None
    enabled: bool | None = None
    # start_time 和 expire_time 已弃用，不再限制时间
    # start_time: datetime | None = None
    # expire_time: datetime | None = None
    total_limit: int | None = None
    daily_limit: int | None = None
    monthly_limit: int | None = None
    qps_limit: int | None = None
    concurrent_limit: int | None = None
    param_override: dict | None = None
    remark: str | None = None

    # start_time/expire_time 已弃用，对应的 validator 也注释掉
    # @field_validator("start_time", "expire_time", mode="before")
    # @classmethod
    # def strip_tz(cls, v: Any) -> Any:
    #     if isinstance(v, datetime) and v.tzinfo is not None:
    #         return v.replace(tzinfo=None)
    #     if isinstance(v, str):
    #         try:
    #             dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
    #             if dt.tzinfo is not None:
    #                 return dt.replace(tzinfo=None)
    #         except (ValueError, TypeError):
    #             pass
    #     return v


class TenantModelConfigOut(BaseModel):
    config_id: int
    tenant_id: str
    function_code: str
    endpoint_id: int
    enabled: bool
    start_time: datetime | None = None
    expire_time: datetime | None = None
    total_limit: int | None = None
    used_total: int = 0
    daily_limit: int | None = None
    monthly_limit: int | None = None
    qps_limit: int | None = None
    concurrent_limit: int | None = None
    param_override: dict | None = None
    remark: str | None = None
    create_time: datetime | None = None
    update_time: datetime | None = None


# =============================================================================
# AI使用充值订单 AiRechargeOrder
# =============================================================================

class RechargeOrderCreate(BaseModel):
    tenant_id: str = Field(..., max_length=64, description="租户ID")
    endpoint_id: int = Field(..., description="模型端点ID")
    purchase_count: int = Field(..., ge=1, description="购买次数")
    remark: str | None = Field(None, max_length=512, description="备注")


class RechargeOrderUpdate(BaseModel):
    purchase_count: int | None = None
    remark: str | None = None


class RechargeOrderOut(BaseModel):
    order_id: int
    tenant_id: str
    endpoint_id: int
    purchase_count: int
    status: str
    approver_id: int | None = None
    approve_time: datetime | None = None
    remark: str | None = None
    create_time: datetime | None = None
    update_time: datetime | None = None


# =============================================================================
# 调用日志 AiCallLog
# =============================================================================

class CallLogOut(BaseModel):
    log_id: int
    request_id: str
    tenant_id: str
    app_id: int | None = None
    user_id: int | None = None
    function_code: str
    endpoint_id: int | None = None
    provider_id: int | None = None
    request_time: datetime | None = None
    finish_time: datetime | None = None
    duration_ms: int | None = None
    call_status: str
    error_code: str | None = None
    error_message: str | None = None
    input_summary: dict | None = None
    output_summary: dict | None = None
    token_count: int | None = None
    cost_amount: float | None = None
    client_ip: str | None = None
    trace_id: str | None = None
    create_time: datetime | None = None


# =============================================================================
# 调用统计分析
# =============================================================================

class CallStatDailyOut(BaseModel):
    stat_id: int
    stat_date: date
    tenant_id: str
    function_code: str
    endpoint_id: int | None = None
    total_count: int = 0
    success_count: int = 0
    failed_count: int = 0
    blocked_count: int = 0
    timeout_count: int = 0
    avg_duration_ms: float | None = None
    token_count: int = 0
    cost_amount: float = 0


class TenantSummaryItem(BaseModel):
    tenant_id: str
    total_calls: int = 0
    success_calls: int = 0
    failed_calls: int = 0
    blocked_calls: int = 0


# =============================================================================
# Invoke 统一调用 - 严格按规范第7节
# =============================================================================

class InvokeRequest(BaseModel):
    """统一调用请求体"""
    function_code: str = Field(..., description="功能编码，如 image_generate、chat")
    tenant_id: str | None = Field(None, max_length=64, description="租户ID，对应sys_tenant.tenant_id")
    input: dict = Field(default_factory=dict, description="调用输入参数，如 prompt、image_url")
    options: dict | None = Field(None, description="调用选项，如 size、steps、temperature")
    stream: bool = Field(False, description="是否启用SSE流式响应")


class InvokeResult(BaseModel):
    """模型调用结果 - 统一输出格式"""
    result_type: str = Field(..., description="结果类型：image/text/json/vector/file")
    content: str | None = Field(None, description="文本结果，可选")
    result_url: str | None = Field(None, description="文件结果地址，可选")
    result_json: dict | None = None
    raw: dict | None = None


class InvokeResponse(BaseModel):
    """统一调用响应 - 规范第7节定义"""
    code: int | str = 0
    message: str = "success"
    request_id: str = ""
    tenant_id: str | None = None
    function_code: str = ""
    endpoint_code: str | None = None
    data: Any | None = None
