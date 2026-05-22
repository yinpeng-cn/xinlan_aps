"""
cloud_ai 数据模型 - 6 张表，严格按 DDL 映射

所有表使用 CloudAiMixin 提供审计字段和逻辑删除，每个表定义自己的 BigInt 主键。
"""

from datetime import datetime

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import MappedBase


class CloudAiMixin(MappedBase):
    """cloud_ai 表共用字段：审计字段 + 逻辑删除"""
    __abstract__ = True

    create_by: Mapped[int | None] = mapped_column(BigInteger, default=None, comment="创建人用户ID")
    create_time: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, nullable=False, comment="创建时间"
    )
    update_by: Mapped[int | None] = mapped_column(BigInteger, default=None, comment="更新人用户ID")
    update_time: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, onupdate=datetime.now, nullable=False, comment="更新时间"
    )
    deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, comment="逻辑删除标记")


class AiModelProvider(CloudAiMixin):
    """模型供应商表"""
    __tablename__ = "ai_model_provider"
    __table_args__ = (
        {"comment": "AI模型供应商表：统一管理本地模型接入与云端模型接入的供应商信息。"}
    )

    provider_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="供应商主键ID")
    provider_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, comment="供应商编码，全局唯一")
    provider_name: Mapped[str] = mapped_column(String(128), nullable=False, comment="供应商名称，用于前端展示")
    provider_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="供应商类型：local=本地模型，cloud=云端模型")
    base_url: Mapped[str | None] = mapped_column(String(512), default=None, comment="供应商默认基础地址")
    auth_type: Mapped[str] = mapped_column(String(32), default="none", nullable=False, comment="认证方式：none/api_key/bearer/basic/custom")
    auth_config: Mapped[dict | None] = mapped_column(JSON, default=None, comment="供应商级认证配置，JSON格式；敏感字段建议加密保存")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, comment="是否启用：true启用，false停用")
    remark: Mapped[str | None] = mapped_column(String(512), default=None, comment="备注说明")


class AiModelEndpoint(CloudAiMixin):
    """模型端点表"""
    __tablename__ = "ai_model_endpoint"
    __table_args__ = (
        {"comment": "AI模型端点表：描述一个具体可调用模型能力，支持本地模型和云端模型。"}
    )

    endpoint_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="模型端点主键ID")
    provider_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="所属模型供应商ID，关联ai_model_provider")
    endpoint_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, comment="模型端点编码，全局唯一")
    endpoint_name: Mapped[str] = mapped_column(String(128), nullable=False, comment="模型端点名称，用于前端展示")
    model_code: Mapped[str] = mapped_column(String(128), nullable=False, comment="模型编码")
    model_name: Mapped[str | None] = mapped_column(String(128), default=None, comment="模型名称")
    model_version: Mapped[str | None] = mapped_column(String(64), default=None, comment="模型版本")
    capability: Mapped[str] = mapped_column(String(64), nullable=False, comment="模型能力：image_generate/image_recognize/chat/embedding/rerank/ocr/audio/video/custom")
    invoke_url: Mapped[str | None] = mapped_column(String(512), default=None, comment="实际调用地址；为空时使用供应商base_url拼接默认路径")
    http_method: Mapped[str] = mapped_column(String(16), default="POST", nullable=False, comment="调用方式，默认POST")
    request_template: Mapped[dict | None] = mapped_column(JSON, default=None, comment="请求模板，JSON格式，用于把统一入参映射成模型供应商需要的请求体")
    response_mapping: Mapped[dict | None] = mapped_column(JSON, default=None, comment="响应映射，JSON格式，用于把模型供应商响应映射成统一输出格式")
    default_params: Mapped[dict | None] = mapped_column(JSON, default=None, comment="默认模型参数，JSON格式，例如temperature、size、steps、top_p")
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=60, nullable=False, comment="调用超时时间，单位秒")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, comment="是否启用")
    remark: Mapped[str | None] = mapped_column(String(512), default=None, comment="备注说明")


class AiTenantModelConfig(CloudAiMixin):
    """租户模型配置表"""
    __tablename__ = "ai_tenant_model_config"
    __table_args__ = (
        {"comment": "租户模型配置表：按租户和功能选择具体模型端点，并配置访问有效期、总次数、日次数、月次数、QPS和并发限制。"}
    )

    config_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="租户模型配置主键ID")
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True, comment="租户ID，对应现有sys_tenant.tenant_id")
    function_code: Mapped[str] = mapped_column(String(64), nullable=False, comment="业务功能编码")
    endpoint_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="租户该功能实际使用的模型端点ID，关联ai_model_endpoint")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, comment="是否启用该租户模型调用配置")
    start_time: Mapped[datetime | None] = mapped_column(DateTime, default=None, comment="访问开始时间；为空表示立即生效")
    expire_time: Mapped[datetime | None] = mapped_column(DateTime, default=None, comment="访问到期时间；为空表示不限制到期")
    total_limit: Mapped[int | None] = mapped_column(BigInteger, default=None, comment="总调用次数限制；为空表示不限总次数")
    used_total: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False, comment="已使用总调用次数")
    daily_limit: Mapped[int | None] = mapped_column(BigInteger, default=None, comment="每日调用次数限制；为空表示不限")
    monthly_limit: Mapped[int | None] = mapped_column(BigInteger, default=None, comment="每月调用次数限制；为空表示不限")
    qps_limit: Mapped[int | None] = mapped_column(Integer, default=None, comment="每秒请求数限制；为空表示不限")
    concurrent_limit: Mapped[int | None] = mapped_column(Integer, default=None, comment="并发调用数限制；为空表示不限")
    param_override: Mapped[dict | None] = mapped_column(JSON, default=None, comment="租户级模型参数覆盖，JSON格式")
    remark: Mapped[str | None] = mapped_column(String(512), default=None, comment="备注说明")


class AiCallerApp(CloudAiMixin):
    """调用方应用表"""
    __tablename__ = "ai_caller_app"
    __table_args__ = (
        {"comment": "AI调用方应用表：管理调用统一AI接口的应用和Token。"}
    )

    app_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="调用方应用主键ID")
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True, comment="调用方所属租户ID，对应sys_tenant.tenant_id")
    app_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, comment="调用方应用编码，全局唯一")
    app_name: Mapped[str] = mapped_column(String(128), nullable=False, comment="调用方应用名称")
    token_hash: Mapped[str] = mapped_column(String(256), nullable=False, comment="调用Token的哈希值，不保存明文Token")
    token_prefix: Mapped[str | None] = mapped_column(String(32), default=None, comment="Token前缀，仅用于前端展示和日志排查")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, comment="调用方是否启用")
    expire_time: Mapped[datetime | None] = mapped_column(DateTime, default=None, comment="调用方Token到期时间；为空表示不过期")
    allowed_functions: Mapped[list | None] = mapped_column(ARRAY(String), default=None, comment="允许调用的功能编码数组")
    allowed_ips: Mapped[list | None] = mapped_column(ARRAY(String), default=None, comment="IP白名单数组")
    remark: Mapped[str | None] = mapped_column(String(512), default=None, comment="备注说明")


class AiCallLog(CloudAiMixin):
    """AI调用日志表"""
    __tablename__ = "ai_call_log"
    __table_args__ = (
        {"comment": "AI模型调用日志表：记录租户、调用方、用户、模型、调用状态、耗时、错误、输入输出摘要和统计指标。"}
    )

    log_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="调用日志主键ID")
    request_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, comment="本次调用请求ID，全局唯一")
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True, comment="租户ID，对应sys_tenant.tenant_id")
    app_id: Mapped[int | None] = mapped_column(BigInteger, default=None, comment="调用方应用ID，外部Token调用时填写")
    user_id: Mapped[int | None] = mapped_column(BigInteger, default=None, comment="登录用户ID，后台用户调用时填写")
    function_code: Mapped[str] = mapped_column(String(64), nullable=False, comment="功能编码")
    endpoint_id: Mapped[int | None] = mapped_column(BigInteger, default=None, comment="实际调用的模型端点ID")
    provider_id: Mapped[int | None] = mapped_column(BigInteger, default=None, comment="实际调用的模型供应商ID")
    request_time: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, nullable=False, comment="请求开始时间")
    finish_time: Mapped[datetime | None] = mapped_column(DateTime, default=None, comment="请求结束时间")
    duration_ms: Mapped[int | None] = mapped_column(Integer, default=None, comment="调用耗时，单位毫秒")
    call_status: Mapped[str] = mapped_column(String(32), nullable=False, comment="调用状态：success成功/failed失败/blocked拦截/timeout超时")
    error_code: Mapped[str | None] = mapped_column(String(64), default=None, comment="失败或拦截错误码")
    error_message: Mapped[str | None] = mapped_column(Text, default=None, comment="失败或拦截错误描述")
    input_summary: Mapped[dict | None] = mapped_column(JSON, default=None, comment="输入摘要，JSON格式")
    output_summary: Mapped[dict | None] = mapped_column(JSON, default=None, comment="输出摘要，JSON格式")
    request_size: Mapped[int | None] = mapped_column(BigInteger, default=None, comment="请求大小，单位字节")
    response_size: Mapped[int | None] = mapped_column(BigInteger, default=None, comment="响应大小，单位字节")
    token_count: Mapped[int | None] = mapped_column(BigInteger, default=None, comment="Token数量或等效计量值")
    cost_amount: Mapped[float | None] = mapped_column(Numeric(18, 6), default=None, comment="本次调用费用估算")
    client_ip: Mapped[str | None] = mapped_column(String(64), default=None, comment="调用方IP地址")
    user_agent: Mapped[str | None] = mapped_column(String(512), default=None, comment="调用方User-Agent")
    trace_id: Mapped[str | None] = mapped_column(String(128), default=None, comment="链路追踪ID")


class AiCallStatDaily(CloudAiMixin):
    """AI调用日统计表"""
    __tablename__ = "ai_call_stat_daily"
    __table_args__ = (
        UniqueConstraint("stat_date", "tenant_id", "function_code", "endpoint_id", name="uq_ai_call_stat_daily"),
        {"comment": "AI调用日统计表：按租户、功能、模型端点、日期统计调用量。"}
    )

    stat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="统计主键ID")
    stat_date: Mapped[datetime] = mapped_column(Date, nullable=False, comment="统计日期")
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, comment="租户ID，对应sys_tenant.tenant_id")
    function_code: Mapped[str] = mapped_column(String(64), nullable=False, comment="功能编码")
    endpoint_id: Mapped[int | None] = mapped_column(BigInteger, default=None, comment="模型端点ID，可为空表示按功能聚合")
    total_count: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False, comment="总调用次数")
    success_count: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False, comment="成功次数")
    failed_count: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False, comment="失败次数")
    blocked_count: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False, comment="被拦截次数")
    timeout_count: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False, comment="超时次数")
    avg_duration_ms: Mapped[float | None] = mapped_column(Numeric(18, 2), default=None, comment="平均耗时，单位毫秒")
    token_count: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False, comment="Token总数或等效计量值")
    cost_amount: Mapped[float] = mapped_column(Numeric(18, 6), default=0, nullable=False, comment="费用合计")
