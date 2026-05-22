"""
cloud_ai 统一调用入口服务 - 严格按规范第6节18步流程

流程：
1. 接收请求 → 2. 生成 request_id → 3. 识别调用方 → 4. 识别 tenant_id
5. 校验租户有效性 → 6. 校验调用方权限 → 7. 查询租户模型配置
8-10. 校验配额 → 11. 查询端点和供应商 → 12. 合并参数
13. 选择适配器 → 14. 调用模型 → 15. 转换响应 → 16. 更新用量
17. 写入日志 → 18. 返回结果
"""

import uuid
from datetime import datetime

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cloud_ai.models import (
    AiModelProvider,
    AiModelEndpoint,
    AiTenantModelConfig,
    AiCallerApp,
    AiCallLog,
    AiCallStatDaily,
)
from app.cloud_ai.token_service import validate_token
from app.cloud_ai.quota_service import check_quota
from app.cloud_ai.schemas import InvokeRequest, InvokeResult, InvokeResponse


async def invoke_model(
    db: AsyncSession,
    request: Request,
    body: InvokeRequest,
    current_user=None,
) -> InvokeResponse:
    """
    统一模型调用入口 - 严格按规范的18步流程实现
    """
    # ================================================================
    # 步骤1-2: 接收请求 & 生成 request_id
    # ================================================================
    request_id = f"ai_req_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"
    now = datetime.now()

    # ================================================================
    # 步骤3-5: 识别调用方、租户、校验租户有效性
    # ================================================================
    ai_token = request.headers.get("X-AI-Token", "")
    auth_header = request.headers.get("Authorization", "")

    from app.core.logger import log
    cu_info = "None"
    if current_user is not None:
        cu_info = f"{type(current_user).__name__}(id={getattr(current_user, 'id', '?')})"
    log.info(f"[invoke] ai_token={bool(ai_token)}, auth_header={bool(auth_header)}, current_user={cu_info}")

    caller_app = None
    tenant_id = None
    user_id = None

    # 规则B：优先识别 X-AI-Token（外部应用调用）
    if ai_token:
        caller_app = await validate_token(db, ai_token)
        if caller_app is None:
            return _error_resp(request_id, "AI_TOKEN_INVALID", "调用方Token无效或已过期")
        tenant_id = caller_app.tenant_id
        # 如果同时携带 X-Tenant-Id，必须与 Token 绑定的 tenant_id 一致
        xt_header = request.headers.get("X-Tenant-Id", "")
        if xt_header:
            if xt_header != tenant_id:
                return _error_resp(request_id, "AI_TOKEN_INVALID", "X-Tenant-Id 与Token绑定的租户不一致")
    # 规则A：后台登录用户调用
    elif auth_header and current_user:
        tenant_id = body.tenant_id or getattr(current_user, "tenant_id", None)
        user_id = getattr(current_user, "id", None) or (
            current_user.get("id") if isinstance(current_user, dict) else None
        )
        if not tenant_id:
            return _error_resp(request_id, "AI_TENANT_REQUIRED", "无法识别当前用户的租户信息")
    else:
        return _error_resp(request_id, "AI_AUTH_REQUIRED", "缺少 Authorization 或 X-AI-Token")

    if not tenant_id:
        return _error_resp(request_id, "AI_TENANT_REQUIRED", "无法识别租户")

    function_code = body.function_code

    # ================================================================
    # 步骤6: 校验调用方权限（如果是外部Token调用）
    # ================================================================
    if caller_app and caller_app.allowed_functions:
        if function_code not in caller_app.allowed_functions:
            return _error_resp(request_id, "AI_FUNCTION_FORBIDDEN", "调用方无权访问该功能")

    # ================================================================
    # 步骤7: 查询租户模型配置
    # ================================================================
    stmt = select(AiTenantModelConfig).where(
        AiTenantModelConfig.tenant_id == tenant_id,
        AiTenantModelConfig.function_code == function_code,
        AiTenantModelConfig.deleted == False,
    )
    result = await db.execute(stmt)
    config = result.scalars().first()

    if config is None:
        return _error_resp(request_id, "AI_MODEL_NOT_CONFIGURED", "租户未配置该功能对应模型")

    # ================================================================
    # 步骤8-10: 校验配额（enabled → start_time → expire_time → 次数）
    # ================================================================
    quota_result = await check_quota(db, config)
    if not quota_result.passed:
        # 拦截也需要写日志
        await _write_call_log(
            db, request_id, tenant_id, caller_app, user_id,
            function_code, config.endpoint_id, None,
            "blocked", quota_result.error_code, quota_result.error_msg,
            request, now, None,
        )
        return _error_resp(request_id, quota_result.error_code, quota_result.error_msg)

    # ================================================================
    # 步骤11: 查询模型端点和供应商
    # ================================================================
    stmt = select(AiModelEndpoint).where(
        AiModelEndpoint.endpoint_id == config.endpoint_id,
        AiModelEndpoint.deleted == False,
    )
    result = await db.execute(stmt)
    endpoint = result.scalars().first()

    if endpoint is None or not endpoint.enabled:
        return _error_resp(request_id, "AI_MODEL_DISABLED", "模型端点已停用或不存在")

    stmt = select(AiModelProvider).where(
        AiModelProvider.provider_id == endpoint.provider_id,
        AiModelProvider.deleted == False,
    )
    result = await db.execute(stmt)
    provider = result.scalars().first()

    if provider is None or not provider.enabled:
        return _error_resp(request_id, "AI_MODEL_DISABLED", "模型供应商已停用或不存在")

    # ================================================================
    # 步骤12: 合并模型参数（endpoint.default_params → config.param_override → body.options）
    # ================================================================
    merged_params = {}
    if endpoint.default_params:
        merged_params.update(endpoint.default_params)
    if config.param_override:
        merged_params.update(config.param_override)
    if body.options:
        merged_params.update(body.options)

    # ================================================================
    # 步骤13-14: 选择适配器并发起调用
    # ================================================================
    invoke_result = None
    call_status = "success"
    error_code = None
    error_msg = None
    duration_ms = None

    try:
        from app.cloud_ai.adapters.local_http_adapter import LocalHttpAdapter
        from app.cloud_ai.adapters.cloud_http_adapter import CloudHttpAdapter

        request_start = datetime.now()

        if provider.provider_type == "local":
            adapter = LocalHttpAdapter()
        else:
            adapter = CloudHttpAdapter()

        invoke_result = await adapter.invoke(
            endpoint=endpoint,
            provider=provider,
            payload={"input": body.input, "options": merged_params},
            timeout_seconds=endpoint.timeout_seconds,
        )

        duration_ms = int((datetime.now() - request_start).total_seconds() * 1000)
        call_status = "success"
    except TimeoutError:
        call_status = "timeout"
        error_code = "AI_MODEL_TIMEOUT"
        error_msg = "模型调用超时"
    except Exception as e:
        call_status = "failed"
        error_code = "AI_MODEL_INVOKE_FAILED"
        error_msg = str(e)[:500]

    # ================================================================
    # 步骤16: 更新统计数据和 used_total
    # ================================================================
    await _update_stat(db, config, endpoint.endpoint_id, call_status, duration_ms)
    if call_status == "success":
        config.used_total = (config.used_total or 0) + 1
        await db.flush()

    # ================================================================
    # 步骤17: 写入调用日志
    # ================================================================
    await _write_call_log(
        db, request_id, tenant_id, caller_app, user_id,
        function_code, endpoint.endpoint_id, provider.provider_id,
        call_status, error_code, error_msg,
        request, now, duration_ms,
    )

    # ================================================================
    # 步骤18: 返回统一结果
    # ================================================================
    if call_status != "success":
        return _error_resp(request_id, error_code or "AI_MODEL_INVOKE_FAILED", error_msg or "模型调用失败")

    # 根据端点 response_mapping 动态决定返回内容
    mapping = endpoint.response_mapping or {}
    result_type = mapping.get("result_type", "json")
    if result_type == "text":
        response_data = invoke_result.content
    elif result_type == "url":
        response_data = invoke_result.result_url
    elif result_type == "json":
        response_data = invoke_result.result_json if invoke_result.result_json else invoke_result.raw
    else:
        response_data = invoke_result.raw

    return InvokeResponse(
        code=0,
        message="success",
        request_id=request_id,
        tenant_id=tenant_id,
        function_code=function_code,
        endpoint_code=endpoint.endpoint_code,
        data=response_data,
    )


async def _write_call_log(
    db: AsyncSession,
    request_id: str,
    tenant_id: str,
    caller_app: AiCallerApp | None,
    user_id: int | None,
    function_code: str,
    endpoint_id: int | None,
    provider_id: int | None,
    call_status: str,
    error_code: str | None,
    error_message: str | None,
    request: Request,
    now: datetime,
    duration_ms: int | None,
) -> None:
    """写入调用日志"""
    log_entry = AiCallLog(
        request_id=request_id,
        tenant_id=tenant_id,
        app_id=caller_app.app_id if caller_app else None,
        user_id=user_id,
        function_code=function_code,
        endpoint_id=endpoint_id,
        provider_id=provider_id,
        request_time=now,
        finish_time=now,
        duration_ms=duration_ms,
        call_status=call_status,
        error_code=error_code,
        error_message=error_message,
        client_ip=request.client.host if request.client else None,
        user_agent=request.headers.get("User-Agent", ""),
    )
    db.add(log_entry)
    await db.flush()


async def _update_stat(
    db: AsyncSession,
    config: AiTenantModelConfig,
    endpoint_id: int,
    call_status: str,
    duration_ms: int | None,
) -> None:
    """更新日统计表（先查后改，不依赖数据库约束）"""
    today = datetime.now().date()

    # 查找当日已有记录
    stmt = select(AiCallStatDaily).where(
        AiCallStatDaily.stat_date == today,
        AiCallStatDaily.tenant_id == config.tenant_id,
        AiCallStatDaily.function_code == config.function_code,
        AiCallStatDaily.endpoint_id == endpoint_id,
    )
    result = await db.execute(stmt)
    stat_row = result.scalars().first()

    if stat_row is None:
        # 新增
        stat_row = AiCallStatDaily(
            stat_date=today,
            tenant_id=config.tenant_id,
            function_code=config.function_code,
            endpoint_id=endpoint_id,
            total_count=1,
            success_count=1 if call_status == "success" else 0,
            failed_count=1 if call_status == "failed" else 0,
            blocked_count=1 if call_status == "blocked" else 0,
            timeout_count=1 if call_status == "timeout" else 0,
            avg_duration_ms=duration_ms,
            token_count=0,
            cost_amount=0,
        )
        db.add(stat_row)
    else:
        # 更新
        stat_row.total_count += 1
        if call_status == "success":
            stat_row.success_count += 1
        elif call_status == "failed":
            stat_row.failed_count += 1
        elif call_status == "blocked":
            stat_row.blocked_count += 1
        elif call_status == "timeout":
            stat_row.timeout_count += 1
        stat_row.update_time = datetime.now()
        if duration_ms is not None:
            old_total = stat_row.total_count - 1
            if old_total > 0 and stat_row.avg_duration_ms is not None:
                stat_row.avg_duration_ms = (
                    stat_row.avg_duration_ms * old_total + duration_ms
                ) / stat_row.total_count
            else:
                stat_row.avg_duration_ms = float(duration_ms)

    await db.flush()


def _error_resp(request_id: str, code: str, msg: str) -> InvokeResponse:
    """构造统一的失败响应（规范第7节定义）"""
    return InvokeResponse(
        code=code,
        message=msg,
        request_id=request_id,
        function_code="",
        data=None,
    )
