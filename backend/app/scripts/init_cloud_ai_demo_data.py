"""Seed demo data for the simplified cloud_ai governance module.

Usage:
    cd backend
    python -m app.scripts.init_cloud_ai_demo_data
"""

from __future__ import annotations

import hashlib
import os
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import create_engine, text

from app.config.setting import get_settings


RAW_TOKENS = {
    "demo_portal": "ai_demo_portal_token_20260522",
    "demo_ops": "ai_demo_ops_token_20260522",
}


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode()).hexdigest()


def _scalar(conn: Any, sql: str, params: dict | None = None) -> Any:
    return conn.execute(text(sql), params or {}).scalar()


def _ensure_cloud_ai_tenant_columns(conn: Any) -> None:
    """Keep cloud_ai tenant references aligned with sys_tenant.tenant_id UUID strings."""
    for table_name in (
        "ai_tenant_model_config",
        "ai_caller_app",
        "ai_call_log",
        "ai_call_stat_daily",
    ):
        exists = _scalar(
            conn,
            """
            select 1
            from information_schema.columns
            where table_schema='public'
              and table_name=:table_name
              and column_name='tenant_id'
            """,
            {"table_name": table_name},
        )
        if exists:
            conn.execute(
                text(f"alter table {table_name} alter column tenant_id type varchar(64) using tenant_id::varchar")
            )


def _ensure_default_tenant(conn: Any) -> str:
    tenant = conn.execute(
        text("select id, tenant_id from sys_tenant where status='0' order by id limit 1")
    ).mappings().first()
    if tenant:
        return str(tenant["tenant_id"])

    existing = _scalar(conn, "select tenant_id from sys_tenant where code='cloud-ai-demo'")
    if existing:
        return str(existing)

    tenant_id = uuid4().hex
    created_id = _scalar(
        conn,
        """
        insert into sys_tenant
        (uuid, status, description, created_time, updated_time, tenant_id,
         name, code, "order", contact_name, contact_phone, email, address)
        values
        (:uuid, '0', 'cloud_ai demo tenant', now(), now(), :tenant_id,
         'AI演示租户', 'cloud-ai-demo', 1, '管理员', '13800138000',
         'admin@example.com', '演示地址')
        returning id
        """,
        {"uuid": uuid4().hex, "tenant_id": tenant_id},
    )
    return tenant_id


def _tenant_ids(conn: Any) -> list[str]:
    rows = conn.execute(
        text("select id, tenant_id from sys_tenant where status='0' order by id limit 2")
    ).mappings().all()
    ids = [str(row["tenant_id"]) for row in rows]
    if ids:
        return ids
    return [_ensure_default_tenant(conn)]


def _upsert_provider(conn: Any, data: dict) -> int:
    return int(
        _scalar(
            conn,
            """
            insert into ai_model_provider
            (provider_code, provider_name, provider_type, base_url, auth_type,
             auth_config, enabled, remark, create_time, update_time, deleted)
            values
            (:provider_code, :provider_name, :provider_type, :base_url, :auth_type,
             cast(:auth_config as jsonb), true, :remark, now(), now(), false)
            on conflict (provider_code) do update
            set provider_name=excluded.provider_name,
                provider_type=excluded.provider_type,
                base_url=excluded.base_url,
                auth_type=excluded.auth_type,
                auth_config=excluded.auth_config,
                enabled=true,
                remark=excluded.remark,
                update_time=now(),
                deleted=false
            returning provider_id
            """,
            data,
        )
    )


def _upsert_endpoint(conn: Any, data: dict) -> int:
    return int(
        _scalar(
            conn,
            """
            insert into ai_model_endpoint
            (provider_id, endpoint_code, endpoint_name, model_code, model_name,
             model_version, capability, invoke_url, http_method, request_template,
             response_mapping, default_params, timeout_seconds, enabled, remark,
             create_time, update_time, deleted)
            values
            (:provider_id, :endpoint_code, :endpoint_name, :model_code, :model_name,
             :model_version, :capability, :invoke_url, 'POST', cast(:request_template as jsonb),
             cast(:response_mapping as jsonb), cast(:default_params as jsonb),
             :timeout_seconds, true, :remark, now(), now(), false)
            on conflict (endpoint_code) do update
            set provider_id=excluded.provider_id,
                endpoint_name=excluded.endpoint_name,
                model_code=excluded.model_code,
                model_name=excluded.model_name,
                model_version=excluded.model_version,
                capability=excluded.capability,
                invoke_url=excluded.invoke_url,
                request_template=excluded.request_template,
                response_mapping=excluded.response_mapping,
                default_params=excluded.default_params,
                timeout_seconds=excluded.timeout_seconds,
                enabled=true,
                remark=excluded.remark,
                update_time=now(),
                deleted=false
            returning endpoint_id
            """,
            data,
        )
    )


def _insert_config_if_missing(conn: Any, data: dict) -> int:
    existing = _scalar(
        conn,
        """
        select config_id from ai_tenant_model_config
        where tenant_id=:tenant_id and function_code=:function_code and deleted=false
        """,
        data,
    )
    if existing:
        conn.execute(
            text(
                """
                update ai_tenant_model_config
                set endpoint_id=:endpoint_id,
                    enabled=true,
                    expire_time=:expire_time,
                    total_limit=:total_limit,
                    daily_limit=:daily_limit,
                    monthly_limit=:monthly_limit,
                    qps_limit=:qps_limit,
                    concurrent_limit=:concurrent_limit,
                    remark=:remark,
                    update_time=now()
                where config_id=:config_id
                """
            ),
            {**data, "config_id": existing},
        )
        return int(existing)

    return int(
        _scalar(
            conn,
            """
            insert into ai_tenant_model_config
            (tenant_id, function_code, endpoint_id, enabled, start_time, expire_time,
             total_limit, used_total, daily_limit, monthly_limit, qps_limit,
             concurrent_limit, param_override, remark, create_time, update_time, deleted)
            values
            (:tenant_id, :function_code, :endpoint_id, true, now(), :expire_time,
             :total_limit, 0, :daily_limit, :monthly_limit, :qps_limit,
             :concurrent_limit, null, :remark, now(), now(), false)
            returning config_id
            """,
            data,
        )
    )


def _upsert_caller_app(conn: Any, data: dict) -> int:
    return int(
        _scalar(
            conn,
            """
            insert into ai_caller_app
            (tenant_id, app_code, app_name, token_hash, token_prefix, enabled,
             expire_time, allowed_functions, allowed_ips, remark, create_time,
             update_time, deleted)
            values
            (:tenant_id, :app_code, :app_name, :token_hash, :token_prefix, true,
             :expire_time, :allowed_functions, null, :remark, now(), now(), false)
            on conflict (app_code) do update
            set tenant_id=excluded.tenant_id,
                app_name=excluded.app_name,
                token_hash=excluded.token_hash,
                token_prefix=excluded.token_prefix,
                enabled=true,
                expire_time=excluded.expire_time,
                allowed_functions=excluded.allowed_functions,
                remark=excluded.remark,
                update_time=now(),
                deleted=false
            returning app_id
            """,
            data,
        )
    )


def _insert_log_if_missing(conn: Any, data: dict) -> None:
    conn.execute(
        text(
            """
            insert into ai_call_log
            (request_id, tenant_id, app_id, function_code, endpoint_id, provider_id,
             request_time, finish_time, duration_ms, call_status, error_code,
             error_message, input_summary, output_summary, client_ip, user_agent,
             trace_id, create_time, update_time, deleted)
            values
            (:request_id, :tenant_id, :app_id, :function_code, :endpoint_id, :provider_id,
             :request_time, :request_time + (:duration_ms || ' milliseconds')::interval,
             :duration_ms, :call_status, :error_code, :error_message,
             cast(:input_summary as jsonb), cast(:output_summary as jsonb),
             '127.0.0.1', 'cloud-ai-demo-seed', :trace_id, now(), now(), false)
            on conflict (request_id) do nothing
            """
        ),
        data,
    )


def _refresh_stats(conn: Any) -> None:
    conn.execute(
        text(
            """
            delete from ai_call_stat_daily s
            using (
                select distinct request_time::date as stat_date, tenant_id, function_code, endpoint_id
                from ai_call_log
                where user_agent='cloud-ai-demo-seed'
            ) d
            where s.stat_date=d.stat_date
              and s.tenant_id=d.tenant_id
              and s.function_code=d.function_code
              and coalesce(s.endpoint_id, 0)=coalesce(d.endpoint_id, 0)
            """
        )
    )
    conn.execute(
        text(
            """
            insert into ai_call_stat_daily
            (stat_date, tenant_id, function_code, endpoint_id, total_count,
             success_count, failed_count, blocked_count, timeout_count,
             avg_duration_ms, token_count, cost_amount, create_time, update_time, deleted)
            select
                request_time::date,
                tenant_id,
                function_code,
                endpoint_id,
                count(*) as total_count,
                count(*) filter (where call_status='success') as success_count,
                count(*) filter (where call_status='failed') as failed_count,
                count(*) filter (where call_status='blocked') as blocked_count,
                count(*) filter (where call_status='timeout') as timeout_count,
                avg(duration_ms)::numeric(18,2) as avg_duration_ms,
                0,
                0,
                now(),
                now(),
                false
            from ai_call_log
            where user_agent='cloud-ai-demo-seed'
            group by request_time::date, tenant_id, function_code, endpoint_id
            """
        )
    )


def main() -> None:
    os.environ.setdefault("ENVIRONMENT", "dev")
    settings = get_settings()
    engine = create_engine(settings.DB_URI)
    expire_time = datetime.now() + timedelta(days=180)

    with engine.begin() as conn:
        _ensure_cloud_ai_tenant_columns(conn)
        tenants = _tenant_ids(conn)
        primary_tenant = tenants[0]
        secondary_tenant = tenants[1] if len(tenants) > 1 else tenants[0]

        local_provider = _upsert_provider(
            conn,
            {
                "provider_code": "demo_local_lab",
                "provider_name": "本地演示模型服务",
                "provider_type": "local",
                "base_url": "http://127.0.0.1:9000",
                "auth_type": "none",
                "auth_config": "{}",
                "remark": "本地模型测试供应商",
            },
        )
        cloud_provider = _upsert_provider(
            conn,
            {
                "provider_code": "demo_cloud_gateway",
                "provider_name": "云端演示模型网关",
                "provider_type": "cloud",
                "base_url": "https://api.example.com/v1",
                "auth_type": "bearer",
                "auth_config": '{"tokenHeader":"Authorization","token":"demo-token"}',
                "remark": "云端模型测试供应商",
            },
        )

        endpoints = [
            _upsert_endpoint(conn, {
                "provider_id": local_provider,
                "endpoint_code": "demo_local_chat",
                "endpoint_name": "本地对话模型",
                "model_code": "local-chat-demo",
                "model_name": "Local Chat Demo",
                "model_version": "v1",
                "capability": "chat",
                "invoke_url": "http://127.0.0.1:9000/chat",
                "request_template": "{}",
                "response_mapping": "{}",
                "default_params": '{"temperature":0.7}',
                "timeout_seconds": 30,
                "remark": "本地对话测试端点",
            }),
            _upsert_endpoint(conn, {
                "provider_id": local_provider,
                "endpoint_code": "demo_local_image_generate",
                "endpoint_name": "本地图片生成模型",
                "model_code": "local-sd-demo",
                "model_name": "Local SD Demo",
                "model_version": "v1",
                "capability": "image_generate",
                "invoke_url": "http://127.0.0.1:9000/images/generate",
                "request_template": "{}",
                "response_mapping": "{}",
                "default_params": '{"size":"1024x1024","steps":20}',
                "timeout_seconds": 60,
                "remark": "本地图片生成测试端点",
            }),
            _upsert_endpoint(conn, {
                "provider_id": cloud_provider,
                "endpoint_code": "demo_cloud_chat",
                "endpoint_name": "云端对话模型",
                "model_code": "cloud-chat-demo",
                "model_name": "Cloud Chat Demo",
                "model_version": "v1",
                "capability": "chat",
                "invoke_url": "https://api.example.com/v1/chat",
                "request_template": "{}",
                "response_mapping": "{}",
                "default_params": '{"temperature":0.5}',
                "timeout_seconds": 45,
                "remark": "云端对话测试端点",
            }),
            _upsert_endpoint(conn, {
                "provider_id": cloud_provider,
                "endpoint_code": "demo_cloud_ocr",
                "endpoint_name": "云端OCR模型",
                "model_code": "cloud-ocr-demo",
                "model_name": "Cloud OCR Demo",
                "model_version": "v1",
                "capability": "ocr",
                "invoke_url": "https://api.example.com/v1/ocr",
                "request_template": "{}",
                "response_mapping": "{}",
                "default_params": "{}",
                "timeout_seconds": 45,
                "remark": "云端OCR测试端点",
            }),
            _upsert_endpoint(conn, {
                "provider_id": cloud_provider,
                "endpoint_code": "demo_cloud_embedding",
                "endpoint_name": "云端向量模型",
                "model_code": "cloud-embedding-demo",
                "model_name": "Cloud Embedding Demo",
                "model_version": "v1",
                "capability": "embedding",
                "invoke_url": "https://api.example.com/v1/embeddings",
                "request_template": "{}",
                "response_mapping": "{}",
                "default_params": '{"dimension":1024}',
                "timeout_seconds": 30,
                "remark": "云端向量测试端点",
            }),
        ]

        configs = [
            (primary_tenant, "chat", endpoints[0]),
            (primary_tenant, "image_generate", endpoints[1]),
            (primary_tenant, "embedding", endpoints[4]),
            (secondary_tenant, "chat", endpoints[2]),
            (secondary_tenant, "ocr", endpoints[3]),
        ]
        for tenant_id, function_code, endpoint_id in configs:
            _insert_config_if_missing(
                conn,
                {
                    "tenant_id": tenant_id,
                    "function_code": function_code,
                    "endpoint_id": endpoint_id,
                    "expire_time": expire_time,
                    "total_limit": 100000,
                    "daily_limit": 5000,
                    "monthly_limit": 50000,
                    "qps_limit": 20,
                    "concurrent_limit": 10,
                    "remark": "演示租户模型配置",
                },
            )

        app1 = _upsert_caller_app(
            conn,
            {
                "tenant_id": primary_tenant,
                "app_code": "demo_portal",
                "app_name": "演示门户调用方",
                "token_hash": _hash_token(RAW_TOKENS["demo_portal"]),
                "token_prefix": "ai_demo_por...",
                "expire_time": expire_time,
                "allowed_functions": ["chat", "image_generate", "embedding"],
                "remark": "演示调用方 Token",
            },
        )
        app2 = _upsert_caller_app(
            conn,
            {
                "tenant_id": secondary_tenant,
                "app_code": "demo_ops",
                "app_name": "演示运维调用方",
                "token_hash": _hash_token(RAW_TOKENS["demo_ops"]),
                "token_prefix": "ai_demo_ops...",
                "expire_time": expire_time,
                "allowed_functions": ["chat", "ocr"],
                "remark": "演示调用方 Token",
            },
        )

        now = datetime.now()
        log_rows = [
            (primary_tenant, app1, "chat", endpoints[0], local_provider, "success", None, None, 321),
            (primary_tenant, app1, "image_generate", endpoints[1], local_provider, "success", None, None, 1850),
            (primary_tenant, app1, "embedding", endpoints[4], cloud_provider, "failed", "AI_MODEL_INVOKE_FAILED", "demo failed call", 640),
            (secondary_tenant, app2, "chat", endpoints[2], cloud_provider, "success", None, None, 512),
            (secondary_tenant, app2, "ocr", endpoints[3], cloud_provider, "timeout", "AI_MODEL_TIMEOUT", "demo timeout", 3000),
            (secondary_tenant, app2, "image_generate", endpoints[1], local_provider, "blocked", "AI_FUNCTION_FORBIDDEN", "demo forbidden", 12),
        ]
        for index, row in enumerate(log_rows, start=1):
            tenant_id, app_id, function_code, endpoint_id, provider_id, status, error_code, error_message, duration_ms = row
            _insert_log_if_missing(
                conn,
                {
                    "request_id": f"ai_demo_{now.strftime('%Y%m%d')}_{index:02d}",
                    "tenant_id": tenant_id,
                    "app_id": app_id,
                    "function_code": function_code,
                    "endpoint_id": endpoint_id,
                    "provider_id": provider_id,
                    "request_time": now - timedelta(minutes=index * 15),
                    "duration_ms": duration_ms,
                    "call_status": status,
                    "error_code": error_code,
                    "error_message": error_message,
                    "input_summary": '{"prompt":"demo"}',
                    "output_summary": '{"result":"demo"}',
                    "trace_id": uuid4().hex,
                },
            )

        _refresh_stats(conn)

    print("cloud_ai demo data initialized.")
    print(f"demo_portal raw token: {RAW_TOKENS['demo_portal']}")
    print(f"demo_ops raw token: {RAW_TOKENS['demo_ops']}")


if __name__ == "__main__":
    main()
