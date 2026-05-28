"""
cloud_ai 统一调用入口服务 - 严格按规范第6节18步流程

流程：
1. 接收请求 → 2. 生成 request_id → 3. 识别调用方 → 4. 识别 tenant_id
5. 校验租户有效性 → 6. 校验调用方权限 → 7. 查询租户模型配置
8-10. 校验配额 → 11. 查询端点和供应商 → 12. 合并参数
13. 选择适配器 → 14. 调用模型 → 15. 转换响应 → 16. 更新用量
17. 写入日志 → 18. 返回结果
"""

import json
import uuid
from datetime import datetime, date
from decimal import Decimal
from types import SimpleNamespace
from typing import Any, AsyncGenerator

from fastapi import BackgroundTasks, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cloud_ai.models import (
    AiModelProvider,
    AiModelEndpoint,
    AiTenantModelConfig,
    AiCallLog,
    AiCallStatDaily,
)
from app.cloud_ai.quota_service import check_quota
from app.cloud_ai.schemas import InvokeRequest, InvokeResult, InvokeResponse
from app.core.database import async_db_session
from app.core.redis_crud import RedisCURD
from app.core.logger import log
from app.cloud_ai.adapters.local_http_adapter import LocalHttpAdapter
from app.cloud_ai.adapters.cloud_http_adapter import CloudHttpAdapter

# 适配器单例（无状态，可复用）
_local_adapter = LocalHttpAdapter()
_cloud_adapter = CloudHttpAdapter()

# Redis 缓存 TTL（秒）
CACHE_TTL = 60


class _InvokeError(Exception):
    """内部异常，携带错误信息和调用上下文"""
    def __init__(self, request_id, code, msg, tenant_id=None, user_id=None,
                 function_code=None, endpoint_id=None, blocked=False,
                 client_host=None, user_agent=None, now=None):
        self.request_id = request_id
        self.code = code
        self.msg = msg
        self.tenant_id = tenant_id
        self.user_id = user_id
        self.function_code = function_code
        self.endpoint_id = endpoint_id
        self.blocked = blocked
        self.client_host = client_host
        self.user_agent = user_agent
        self.now = now


async def _prepare_invoke_context(
    db: AsyncSession,
    request: Request,
    body: InvokeRequest,
    current_user=None,
) -> dict:
    """
    执行步骤1-12：认证 → 配置 → 配额 → 端点 → 参数合并
    成功返回上下文字典，失败抛出 _InvokeError
    """
    redis = getattr(request.app.state, "redis", None)
    request_id = f"ai_req_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"
    now = datetime.now()

    # 步骤3-5: 认证
    auth_header = request.headers.get("Authorization", "")
    if not auth_header or current_user is None:
        raise _InvokeError(request_id, "AI_AUTH_REQUIRED", "缺少 Authorization")

    tenant_id = body.tenant_id or getattr(current_user, "tenant_id", None)
    user_id = getattr(current_user, "id", None) or (
        current_user.get("id") if isinstance(current_user, dict) else None
    )
    if not tenant_id:
        raise _InvokeError(request_id, "AI_TENANT_REQUIRED", "无法识别当前用户的租户信息")

    function_code = body.function_code

    # 步骤7: 查询租户模型配置（每次都从DB读取，避免缓存与事务竞态导致旧数据被缓存）
    stmt = select(AiTenantModelConfig).where(
        AiTenantModelConfig.tenant_id == tenant_id,
        AiTenantModelConfig.function_code == function_code,
        AiTenantModelConfig.deleted == False,
    )
    result = await db.execute(stmt)
    config = result.scalars().first()

    if config is None:
        raise _InvokeError(request_id, "AI_MODEL_NOT_CONFIGURED", "租户未配置该功能对应模型",
                          tenant_id=tenant_id, user_id=user_id, function_code=function_code,
                          client_host=request.client.host if request.client else None,
                          user_agent=request.headers.get("User-Agent", ""), now=now)

    # 步骤8-10: 校验配额
    quota_result = await check_quota(db, config, redis=redis)
    if not quota_result.passed:
        raise _InvokeError(request_id, quota_result.error_code, quota_result.error_msg,
                          tenant_id=tenant_id, user_id=user_id,
                          function_code=function_code, endpoint_id=config.endpoint_id,
                          blocked=True,
                          client_host=request.client.host if request.client else None,
                          user_agent=request.headers.get("User-Agent", ""), now=now)

    # 步骤11: 查询端点与供应商
    endpoint = await _get_cached_obj(db, redis, AiModelEndpoint, config.endpoint_id,
                                      "endpoint_id", "ai:endpoint")
    if endpoint is None or not endpoint.enabled:
        raise _InvokeError(request_id, "AI_MODEL_DISABLED", "模型端点已停用或不存在",
                          tenant_id=tenant_id, user_id=user_id, function_code=function_code,
                          client_host=request.client.host if request.client else None,
                          user_agent=request.headers.get("User-Agent", ""), now=now)

    provider = await _get_cached_obj(db, redis, AiModelProvider, endpoint.provider_id,
                                      "provider_id", "ai:provider")
    if provider is None or not provider.enabled:
        raise _InvokeError(request_id, "AI_MODEL_DISABLED", "模型供应商已停用或不存在",
                          tenant_id=tenant_id, user_id=user_id, function_code=function_code,
                          endpoint_id=config.endpoint_id,
                          client_host=request.client.host if request.client else None,
                          user_agent=request.headers.get("User-Agent", ""), now=now)

    # 步骤12: 合并参数
    merged_params = {}
    if endpoint.default_params:
        merged_params.update(endpoint.default_params)
    if config.param_override:
        merged_params.update(config.param_override)
    if body.options:
        merged_params.update(body.options)

    return {
        "redis": redis,
        "request_id": request_id,
        "now": now,
        "tenant_id": tenant_id,
        "user_id": user_id,
        "function_code": function_code,
        "config": config,
        "endpoint": endpoint,
        "provider": provider,
        "merged_params": merged_params,
    }


def _model_to_dict(model: Any) -> dict | None:
    """将 SQLAlchemy 模型转为可序列化字典（处理 Decimal、datetime、date 等特殊类型）"""
    if model is None:
        return None
    data = {}
    for key, value in model.__dict__.items():
        if key.startswith('_'):
            continue
        if isinstance(value, datetime):
            value = value.isoformat()
        elif isinstance(value, date):
            value = value.isoformat()
        elif isinstance(value, Decimal):
            value = int(value) if value == value.to_integral_value() else float(value)
        data[key] = value
    return data


async def _get_cached_obj(db: AsyncSession, redis: Any, model_cls: Any, model_id: int,
                           id_field: str, cache_prefix: str) -> Any:
    """缓存优先查询：先查 Redis，未命中则查 DB"""
    cache_key = f"{cache_prefix}:{model_id}"
    if redis:
        cached_raw = await RedisCURD(redis).get(cache_key)
        if cached_raw:
            try:
                # RedisCURD.get() 返回 bytes，需解码为 str 再解析 JSON
                if isinstance(cached_raw, bytes):
                    cached_raw = cached_raw.decode('utf-8')
                if isinstance(cached_raw, str):
                    cached = json.loads(cached_raw)
                    obj = SimpleNamespace(**cached)
                    # 恢复 datetime 字段
                    for f in ('create_time', 'update_time', 'start_time', 'expire_time'):
                        v = getattr(obj, f, None)
                        if isinstance(v, str):
                            setattr(obj, f, datetime.fromisoformat(v))
                    return obj
            except Exception as e:
                log.warning(f"Redis缓存反序列化失败 ({cache_key}): {e}")
    # 查 DB
    stmt = select(model_cls).where(
        getattr(model_cls, id_field) == model_id,
        model_cls.deleted == False,
    )
    result = await db.execute(stmt)
    obj = result.scalars().first()
    if obj and redis:
        try:
            await RedisCURD(redis).set(cache_key, _model_to_dict(obj), CACHE_TTL)
        except Exception as e:
            log.warning(f"Redis缓存写入失败 ({cache_key}): {e}")
    return obj


async def _send_quota_alert_bg(
    tenant_id: str,
    function_code: str,
    endpoint_id: int,
    error_code: str,
) -> None:
    """后台发送配额预警邮件（独立DB会话，不阻塞响应）"""
    if error_code not in ("AI_QUOTA_EXCEEDED", "AI_ACCESS_EXPIRED", "AI_QUOTA_WARNING"):
        return

    try:
        from app.api.v1.module_system.notice_template.model import NoticeTemplateModel
        from app.api.v1.module_system.tenant.model import TenantModel
        from app.api.v1.module_system.params.model import ParamsModel
        from app.utils.email_util import render_template, send_email_by_config

        async with async_db_session() as session:
            # 查询通知模板
            stmt = select(NoticeTemplateModel).where(
                NoticeTemplateModel.name == "ai_quota_alert",
                NoticeTemplateModel.status == "0",
                NoticeTemplateModel.type == "email",
            )
            result = await session.execute(stmt)
            template = result.scalars().first()

            if not template:
                log.warning("未找到通知模板 'ai_quota_alert'，跳过配额预警邮件")
                return
            if not template.smtp_host or not template.smtp_sender or not template.smtp_passcode:
                log.warning("通知模板 'ai_quota_alert' SMTP配置不完整，跳过邮件发送")
                return

            # 查询租户信息
            tenant_stmt = select(TenantModel).where(
                TenantModel.tenant_id == tenant_id,
                TenantModel.status == "0",
            )
            tenant_result = await session.execute(tenant_stmt)
            tenant = tenant_result.scalars().first()
            if not tenant or not tenant.email:
                log.warning(f"租户 {tenant_id} 不存在或未设置邮箱，跳过配额预警邮件")
                return

            # 查询端点名称
            endpoint_stmt = select(AiModelEndpoint).where(
                AiModelEndpoint.endpoint_id == endpoint_id,
                AiModelEndpoint.deleted == False,
            )
            endpoint_result = await session.execute(endpoint_stmt)
            endpoint = endpoint_result.scalars().first()
            endpoint_name = endpoint.endpoint_name if endpoint else f"端点#{endpoint_id}"

            # 查询配额信息
            config_stmt = select(AiTenantModelConfig).where(
                AiTenantModelConfig.tenant_id == tenant_id,
                AiTenantModelConfig.function_code == function_code,
                AiTenantModelConfig.endpoint_id == endpoint_id,
                AiTenantModelConfig.deleted == False,
            )
            config_result = await session.execute(config_stmt)
            config = config_result.scalars().first()

            total_limit = int(config.total_limit) if config and config.total_limit else 0
            used_total = int(config.used_total) if config and config.used_total else 0
            remaining = max(0, total_limit - used_total)

            # 主动预警特殊处理：读取 sys_param 阈值，剩余未低于阈值时不发送
            if error_code == "AI_QUOTA_WARNING":
                param_stmt = select(ParamsModel).where(
                    ParamsModel.config_key == "ai_quota_alert_threshold",
                    ParamsModel.status == "0",
                )
                param_result = await session.execute(param_stmt)
                param = param_result.scalars().first()
                threshold = int(param.config_value) if param and param.config_value else 5
                if remaining > threshold or remaining <= 0:
                    log.debug(f"配额预警跳过: tenant={tenant_id}, remaining={remaining}, threshold={threshold}")
                    return

            # 渲染模板
            variables = {
                "tenant_name": tenant.name or tenant_id,
                "endpoint_name": endpoint_name,
                "remaining": str(remaining),
                "total_limit": str(total_limit),
                "alert_time": datetime.now().strftime("%Y-%m-%d %H:%M"),
            }

            subject = render_template(template.title, variables)
            content = render_template(template.content or "", variables)

            send_email_by_config(
                smtp_host=template.smtp_host,
                smtp_port=template.smtp_port or 465,
                smtp_sender=template.smtp_sender,
                smtp_passcode=template.smtp_passcode,
                to_emails=[tenant.email],
                subject=subject,
                content=content,
                smtp_ssl=template.smtp_ssl if template.smtp_ssl is not None else True,
            )
            log.info(f"配额预警邮件已发送: tenant={tenant.name}, remaining={remaining}")
    except Exception as e:
        log.error(f"配额预警邮件发送失败: {e}")


async def invoke_model(
    db: AsyncSession,
    request: Request,
    body: InvokeRequest,
    current_user=None,
    background_tasks: BackgroundTasks | None = None,
) -> InvokeResponse:
    """
    统一模型调用入口（非流式）- 严格按规范的18步流程实现
    """
    try:
        ctx = await _prepare_invoke_context(db, request, body, current_user)
    except _InvokeError as e:
        if e.blocked and background_tasks:
            background_tasks.add_task(
                _write_call_log_bg,
                e.request_id, e.tenant_id, e.user_id,
                e.function_code, e.endpoint_id, None,
                "blocked", e.code, e.msg,
                e.client_host, e.user_agent,
                e.now.isoformat() if e.now else datetime.now().isoformat(), None,
            )
            background_tasks.add_task(
                _update_stat_bg,
                e.tenant_id, e.function_code, e.endpoint_id or 0, None,
                "blocked", None,
            )
            background_tasks.add_task(
                _send_quota_alert_bg,
                e.tenant_id, e.function_code, e.endpoint_id or 0, e.code,
            )
        return _error_resp(e.request_id, e.code, e.msg)

    redis = ctx["redis"]
    request_id = ctx["request_id"]
    now = ctx["now"]
    tenant_id = ctx["tenant_id"]
    user_id = ctx["user_id"]
    function_code = ctx["function_code"]
    config = ctx["config"]
    endpoint = ctx["endpoint"]
    provider = ctx["provider"]
    merged_params = ctx["merged_params"]

    # 主动配额预警：剩余次数低于阈值时提前发送预警邮件
    if background_tasks and config.total_limit and config.total_limit > 0:
        _remaining = int(config.total_limit - (config.used_total or 0))
        if _remaining > 0:
            background_tasks.add_task(
                _send_quota_alert_bg,
                config.tenant_id, function_code, config.endpoint_id or 0, "AI_QUOTA_WARNING",
            )

    # ================================================================
    # 步骤13-14: 选择适配器并发起调用
    # ================================================================
    invoke_result = None
    call_status = "success"
    error_code = None
    error_msg = None
    duration_ms = None

    # 并发限制：INCR + 校验（超过限制则跳过模型调用）
    _concurrent_key = None
    if config.concurrent_limit is not None and config.concurrent_limit > 0 and redis:
        _eid = config.endpoint_id or 0
        _concurrent_key = f"ai:concurrent:{tenant_id}:{function_code}:{_eid}"
        try:
            _val = await RedisCURD(redis).incr(_concurrent_key)
            await RedisCURD(redis).expire(_concurrent_key, 60)
            if _val > config.concurrent_limit:
                await RedisCURD(redis).incr(_concurrent_key, -1)
                _concurrent_key = None
                call_status = "blocked"
                error_code = "AI_CONCURRENT_EXCEEDED"
                error_msg = "并发调用数超过限制"
        except Exception:
            _concurrent_key = None

    try:
        if call_status == "success":
            request_start = datetime.now()

            adapter = _local_adapter if provider.provider_type == "local" else _cloud_adapter

            invoke_result = await adapter.invoke(
                endpoint=endpoint,
                provider=provider,
                payload={"input": body.input, "options": merged_params},
                timeout_seconds=endpoint.timeout_seconds,
            )

            duration_ms = int((datetime.now() - request_start).total_seconds() * 1000)
    except TimeoutError:
        call_status = "timeout"
        error_code = "AI_MODEL_TIMEOUT"
        error_msg = "模型调用超时"
    except Exception as e:
        call_status = "failed"
        error_code = "AI_MODEL_INVOKE_FAILED"
        error_msg = str(e)[:500]
    finally:
        if _concurrent_key:
            try:
                await RedisCURD(redis).incr(_concurrent_key, -1)
            except Exception:
                pass

    # 步骤16: 更新统计数据
    # 注意：used_total 由后台任务 _update_stat_bg 统一递增，此处只更新 Redis 计数器
    # ================================================================
    if call_status == "success":
        if redis:
            try:
                today_str = date.today().isoformat()
                month_str = date.today().strftime('%Y-%m')
                eid = config.endpoint_id or 0

                # 总计数器（长期有效，用于 total_limit）
                await RedisCURD(redis).incr(f"ai:counter:total:{tenant_id}:{function_code}:{eid}")

                # 日计数器（2天TTL）
                dk = f"ai:counter:daily:{tenant_id}:{function_code}:{eid}:{today_str}"
                await RedisCURD(redis).incr(dk)
                await RedisCURD(redis).expire(dk, 172800)

                # 月计数器（32天TTL）
                mk = f"ai:counter:monthly:{tenant_id}:{function_code}:{eid}:{month_str}"
                await RedisCURD(redis).incr(mk)
                await RedisCURD(redis).expire(mk, 2764800)
            except Exception as e:
                log.warning(f"Redis计数器自增失败: {e}")
    if background_tasks:
        background_tasks.add_task(
            _update_stat_bg,
            config.tenant_id, function_code, endpoint.endpoint_id, config.config_id,
            call_status, duration_ms,
        )

    # ================================================================
    # 步骤17: 写入调用日志
    # ================================================================
    if background_tasks:
        background_tasks.add_task(
            _write_call_log_bg,
            request_id, tenant_id, user_id,
            function_code, endpoint.endpoint_id, provider.provider_id,
            call_status, error_code, error_msg,
            request.client.host if request.client else None,
            request.headers.get("User-Agent", ""),
            now.isoformat(), duration_ms,
        )

    # ================================================================
    # 步骤18: 返回统一结果
    # ================================================================
    if call_status != "success":
        return _error_resp(request_id, error_code or "AI_MODEL_INVOKE_FAILED", error_msg or "模型调用失败")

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


async def invoke_model_stream(
    db: AsyncSession,
    request: Request,
    body: InvokeRequest,
    current_user=None,
) -> AsyncGenerator[str, None]:
    """
    SSE 流式调用模型入口
    产生 SSE data 行（不含 "data: " 前缀）

    事件类型:
    - 模型原始 chunk: OpenAI SSE 格式的 JSON（{choices: [{delta: {content:...}}]}）
    - {"type":"error","code":...,"message":...}  - 错误
    - {"type":"done","request_id":...,...}       - 完成
    """
    redis = getattr(request.app.state, "redis", None)
    now = datetime.now()

    try:
        ctx = await _prepare_invoke_context(db, request, body, current_user)
    except _InvokeError as e:
        yield json.dumps({"type": "error", "code": e.code, "message": e.msg, "request_id": e.request_id})
        return

    redis = ctx["redis"]
    request_id = ctx["request_id"]
    tenant_id = ctx["tenant_id"]
    user_id = ctx["user_id"]
    function_code = ctx["function_code"]
    config = ctx["config"]
    endpoint = ctx["endpoint"]
    provider = ctx["provider"]
    merged_params = ctx["merged_params"]

    # 主动配额预警（流式入口也发送）
    if config.total_limit and config.total_limit > 0:
        _remaining = int(config.total_limit - (config.used_total or 0))
        if _remaining > 0:
            import asyncio
            asyncio.create_task(
                _send_quota_alert_bg(
                    config.tenant_id, function_code, config.endpoint_id or 0, "AI_QUOTA_WARNING",
                )
            )

    # 步骤13-14: 流式调用
    call_status = "success"
    error_code = None
    error_msg = None
    duration_ms = None
    chunk_count = 0
    request_start = datetime.now()

    # 并发限制：INCR + 校验
    _concurrent_key = None
    if config.concurrent_limit is not None and config.concurrent_limit > 0 and redis:
        _eid = config.endpoint_id or 0
        _concurrent_key = f"ai:concurrent:{tenant_id}:{function_code}:{_eid}"
        try:
            _val = await RedisCURD(redis).incr(_concurrent_key)
            await RedisCURD(redis).expire(_concurrent_key, 60)
            if _val > config.concurrent_limit:
                await RedisCURD(redis).incr(_concurrent_key, -1)
                _concurrent_key = None
                call_status = "blocked"
                error_code = "AI_CONCURRENT_EXCEEDED"
                error_msg = "并发调用数超过限制"
        except Exception:
            _concurrent_key = None

    try:
        if call_status == "success":
            adapter = _local_adapter if provider.provider_type == "local" else _cloud_adapter

            async for data_line in adapter.invoke_stream(
                endpoint=endpoint,
                provider=provider,
                payload={"input": body.input, "options": merged_params},
                timeout_seconds=endpoint.timeout_seconds,
            ):
                chunk_count += 1
                yield data_line

            duration_ms = int((datetime.now() - request_start).total_seconds() * 1000)
    except TimeoutError:
        call_status = "timeout"
        error_code = "AI_MODEL_TIMEOUT"
        error_msg = "模型调用超时"
    except Exception as e:
        call_status = "failed"
        error_code = "AI_MODEL_INVOKE_FAILED"
        error_msg = str(e)[:500]
    finally:
        if _concurrent_key:
            try:
                await RedisCURD(redis).incr(_concurrent_key, -1)
            except Exception:
                pass

    # 步骤16: 更新统计
    # 注意：used_total 由下方的 inline DB 写入统一递增，此处只更新 Redis 计数器
    if call_status == "success":
        if redis:
            try:
                today_str = date.today().isoformat()
                month_str = date.today().strftime('%Y-%m')
                eid = config.endpoint_id or 0

                # 总计数器（长期有效，用于 total_limit）
                await RedisCURD(redis).incr(f"ai:counter:total:{tenant_id}:{function_code}:{eid}")

                # 日计数器（2天TTL）
                dk = f"ai:counter:daily:{tenant_id}:{function_code}:{eid}:{today_str}"
                await RedisCURD(redis).incr(dk)
                await RedisCURD(redis).expire(dk, 172800)

                # 月计数器（32天TTL）
                mk = f"ai:counter:monthly:{tenant_id}:{function_code}:{eid}:{month_str}"
                await RedisCURD(redis).incr(mk)
                await RedisCURD(redis).expire(mk, 2764800)
            except Exception as e:
                log.warning(f"[流式]Redis计数器自增失败: {e}")

    # 发送完成事件（先于DB写，让客户端立刻感知完成）
    if call_status != "success":
        yield json.dumps({"type": "error", "code": error_code, "message": error_msg, "request_id": request_id})
    else:
        yield json.dumps({
            "type": "done",
            "request_id": request_id,
            "tenant_id": tenant_id,
            "function_code": function_code,
            "endpoint_code": endpoint.endpoint_code,
            "duration_ms": duration_ms,
            "chunk_count": chunk_count,
        })

    # 步骤17: 写日志+统计（客户端已完成，不阻塞感知时间）
    try:
        async with async_db_session() as session:
            async with session.begin():
                if call_status == "success":
                    today = date.today()
                    stmt = select(AiCallStatDaily).where(
                        AiCallStatDaily.stat_date == today,
                        AiCallStatDaily.tenant_id == tenant_id,
                        AiCallStatDaily.function_code == function_code,
                        AiCallStatDaily.endpoint_id == endpoint.endpoint_id,
                    )
                    r = await session.execute(stmt)
                    stat_row = r.scalars().first()
                    if stat_row is None:
                        stat_row = AiCallStatDaily(
                            stat_date=today, tenant_id=tenant_id,
                            function_code=function_code, endpoint_id=endpoint.endpoint_id,
                            total_count=1, success_count=1,
                        )
                        session.add(stat_row)
                    else:
                        stat_row.total_count += 1
                        stat_row.success_count += 1
                        stat_row.update_time = datetime.now()

                # 同步更新 AiTenantModelConfig.used_total（流式调用在此统一递增）
                if config.config_id:
                    up_stmt = select(AiTenantModelConfig).where(
                        AiTenantModelConfig.config_id == config.config_id,
                        AiTenantModelConfig.deleted == False,
                    )
                    up_r = await session.execute(up_stmt)
                    up_obj = up_r.scalars().first()
                    if up_obj:
                        up_obj.used_total = (up_obj.used_total or 0) + 1
                        up_obj.update_time = datetime.now()

                log_entry = AiCallLog(
                    request_id=request_id,
                    tenant_id=tenant_id,
                    app_id=None,
                    user_id=user_id,
                    function_code=function_code,
                    endpoint_id=endpoint.endpoint_id,
                    provider_id=provider.provider_id,
                    request_time=now,
                    finish_time=datetime.now(),
                    duration_ms=duration_ms,
                    call_status=call_status,
                    error_code=error_code,
                    error_message=error_msg,
                    client_ip=request.client.host if request.client else None,
                    user_agent=request.headers.get("User-Agent", ""),
                )
                session.add(log_entry)
    except Exception as e:
        log.error(f"流式后台写入日志/统计失败: {e}")


async def _write_call_log_bg(
    request_id: str,
    tenant_id: str,
    user_id: int | None,
    function_code: str,
    endpoint_id: int | None,
    provider_id: int | None,
    call_status: str,
    error_code: str | None,
    error_message: str | None,
    client_ip: str | None,
    user_agent: str,
    now_str: str,
    duration_ms: int | None,
) -> None:
    """后台写入调用日志（独立DB会话，不阻塞响应）"""
    now = datetime.fromisoformat(now_str) if isinstance(now_str, str) else datetime.now()
    try:
        async with async_db_session() as session:
            async with session.begin():
                log_entry = AiCallLog(
                    request_id=request_id,
                    tenant_id=tenant_id,
                    app_id=None,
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
                    client_ip=client_ip,
                    user_agent=user_agent,
                )
                session.add(log_entry)
    except Exception as e:
        log.error(f"后台写入调用日志失败: {e}")


async def _update_stat_bg(
    tenant_id: str,
    function_code: str,
    endpoint_id: int,
    config_id: int | None,
    call_status: str,
    duration_ms: int | None,
) -> None:
    """后台更新日统计 + used_total（独立DB会话，独立事务，彼此不干扰）"""
    today = date.today()
    # 先更新 AiCallStatDaily 日统计（独立事务）
    try:
        async with async_db_session() as session:
            async with session.begin():
                stmt = select(AiCallStatDaily).where(
                    AiCallStatDaily.stat_date == today,
                    AiCallStatDaily.tenant_id == tenant_id,
                    AiCallStatDaily.function_code == function_code,
                    AiCallStatDaily.endpoint_id == endpoint_id,
                )
                result = await session.execute(stmt)
                stat_row = result.scalars().first()

                if stat_row is None:
                    stat_row = AiCallStatDaily(
                        stat_date=today,
                        tenant_id=tenant_id,
                        function_code=function_code,
                        endpoint_id=endpoint_id,
                        total_count=1,
                        success_count=1 if call_status == "success" else 0,
                        failed_count=1 if call_status == "failed" else 0,
                        blocked_count=1 if call_status == "blocked" else 0,
                        timeout_count=1 if call_status == "timeout" else 0,
                        avg_duration_ms=float(duration_ms) if duration_ms else None,
                        token_count=0,
                        cost_amount=0,
                    )
                    session.add(stat_row)
                else:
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
    except Exception as e:
        log.error(f"后台日统计更新失败: {e}")

    # 再更新 AiTenantModelConfig.used_total（独立事务，失败不影响日统计）
    if config_id is not None and call_status == "success":
        try:
            async with async_db_session() as session:
                async with session.begin():
                    from app.cloud_ai.models import AiTenantModelConfig as TmConfig
                    up_stmt = select(TmConfig).where(
                        TmConfig.config_id == config_id,
                        TmConfig.deleted == False,
                    )
                    up_r = await session.execute(up_stmt)
                    up_obj = up_r.scalars().first()
                    if up_obj:
                        up_obj.used_total = (up_obj.used_total or 0) + 1
                        up_obj.update_time = datetime.now()
        except Exception as e:
            log.error(f"后台 used_total 更新失败: {e}")


def _error_resp(request_id: str, code: str, msg: str) -> InvokeResponse:
    """构造统一的失败响应（规范第7节定义）"""
    return InvokeResponse(
        code=code,
        message=msg,
        request_id=request_id,
        function_code="",
        data=None,
    )
