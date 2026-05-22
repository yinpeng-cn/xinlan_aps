"""
cloud_ai 清空 + 初始化种子数据脚本

清空 cloud_ai 所有表并重建以下基础配置：
1. 模型供应商（火山引擎 Ark）
2. 模型端点（Doubao 多模态 - image_recognize）
3. 租户模型配置（默认租户 + image_recognize）

用法:
    cd backend
    python -m app.scripts.init_cloud_ai_data
"""

from __future__ import annotations

import json
import os
from datetime import datetime

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.config.setting import get_settings

# 清空顺序（从子表到父表）
TRUNCATE_TABLES = [
    "ai_call_stat_daily",
    "ai_call_log",
    "ai_tenant_model_config",
    "ai_model_endpoint",
    "ai_model_provider",
    "ai_caller_app",
]


def _scalar(conn, sql: str, params: dict | None = None):
    return conn.execute(text(sql), params or {}).scalar()


def truncate_all(conn) -> None:
    """清空所有 cloud_ai 表并重置自增序列"""
    print(">>> 清空 cloud_ai 数据表...")
    for table in TRUNCATE_TABLES:
        conn.execute(text(f"DELETE FROM {table}"))
        print(f"    DELETE FROM {table}")
    # 重置 PostgreSQL 序列
    for table in TRUNCATE_TABLES:
        pk_cols = {
            "ai_call_stat_daily": "stat_id",
            "ai_call_log": "log_id",
            "ai_tenant_model_config": "config_id",
            "ai_model_endpoint": "endpoint_id",
            "ai_model_provider": "provider_id",
            "ai_caller_app": "app_id",
        }
        pk = pk_cols.get(table)
        if pk:
            seq_name = f"{table}_{pk}_seq"
            conn.execute(text(f"ALTER SEQUENCE IF EXISTS {seq_name} RESTART WITH 1"))
            print(f"    重置序列: {seq_name}")
    conn.commit()


def seed_provider(conn, now: str) -> None:
    """创建模型供应商：火山引擎 Ark"""
    print(">>> 创建模型供应商...")
    # 如果已存在火山引擎供应商则跳过
    existing = _scalar(
        conn,
        "SELECT provider_id FROM ai_model_provider WHERE provider_code = :code",
        {"code": "volc_ark"},
    )
    if existing:
        print("    供应商已存在，跳过 (volc_ark)")
        return

    conn.execute(
        text("""
            INSERT INTO ai_model_provider
                (provider_code, provider_name, provider_type, base_url, auth_type, auth_config,
                 enabled, create_time, update_time, deleted)
            VALUES
                (:provider_code, :provider_name, :provider_type, :base_url, :auth_type,
                 :auth_config::json, true, :now, :now, false)
        """),
        {
            "provider_code": "volc_ark",
            "provider_name": "火山引擎 Ark",
            "provider_type": "cloud",
            "base_url": "https://ark.cn-beijing.volces.com/api/v3",
            "auth_type": "bearer",
            "auth_config": '{"token": "在此处填入您的火山引擎API Key"}',
            "now": now,
        },
    )
    print("    ✅ 供应商 volc_ark 已创建（请到供应商管理页面填写真实的 API Key）")


def seed_endpoint(conn, now: str) -> None:
    """创建模型端点：Doubao 多模态识别"""
    print(">>> 创建模型端点...")
    provider_id = _scalar(
        conn,
        "SELECT provider_id FROM ai_model_provider WHERE provider_code = :code",
        {"code": "volc_ark"},
    )
    if not provider_id:
        print("    ❌ 供应商不存在，跳过创建端点")
        return

    existing = _scalar(
        conn,
        "SELECT endpoint_id FROM ai_model_endpoint WHERE endpoint_code = :code",
        {"code": "doubao_vision"},
    )
    if existing:
        print("    端点已存在，跳过 (doubao_vision)")
        return

    conn.execute(
        text("""
            INSERT INTO ai_model_endpoint
                (provider_id, endpoint_code, endpoint_name, model_code, model_name,
                 capability, invoke_url, http_method, request_template, response_mapping,
                 default_params, timeout_seconds, enabled,
                 create_time, update_time, deleted)
            VALUES
                (:provider_id, :endpoint_code, :endpoint_name, :model_code, :model_name,
                 :capability, :invoke_url, :http_method, :request_template::json,
                 :response_mapping::json, :default_params::json, :timeout_seconds, true,
                 :now, :now, false)
        """),
        {
            "provider_id": provider_id,
            "endpoint_code": "doubao_vision",
            "endpoint_name": "Doubao 多模态识别",
            "model_code": "doubao-1.5-pro-32k",
            "model_name": "豆包Pro 32K",
            "capability": "image_recognize",
            "invoke_url": "https://ark.cn-beijing.volces.com/api/v3/chat/completions",
            "http_method": "POST",
            "request_template": json.dumps({
                "model": "doubao-1.5-pro-32k",
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": "请详细描述这张图片的内容"},
                            {"type": "image_url", "image_url": {"url": "{{image_base64}}"}}
                        ]
                    }
                ]
            }, ensure_ascii=False),
            "response_mapping": json.dumps({
                "result_type": "text",
                "content_path": "choices[0].message.content",
            }),
            "default_params": json.dumps({"max_tokens": 2048, "temperature": 0.7}),
            "timeout_seconds": 120,
            "now": now,
        },
    )
    print("    ✅ 端点 doubao_vision 已创建")


def seed_tenant_config(conn, now: str) -> None:
    """为默认租户创建租户模型配置"""
    print(">>> 创建租户模型配置...")
    # 获取第一个启用的租户
    tenant_id = _scalar(
        conn,
        "SELECT tenant_id FROM sys_tenant WHERE status = '0' ORDER BY id LIMIT 1",
    )
    if not tenant_id:
        print("    ❌ 无可用租户，跳过")
        return

    endpoint_id = _scalar(
        conn,
        "SELECT endpoint_id FROM ai_model_endpoint WHERE endpoint_code = :code",
        {"code": "doubao_vision"},
    )
    if not endpoint_id:
        print("    ❌ 端点不存在，跳过")
        return

    existing = _scalar(
        conn,
        """SELECT config_id FROM ai_tenant_model_config
           WHERE tenant_id = :tid AND function_code = :fc AND deleted = false""",
        {"tid": tenant_id, "fc": "image_recognize"},
    )
    if existing:
        print("    租户配置已存在，跳过")
        return

    conn.execute(
        text("""
            INSERT INTO ai_tenant_model_config
                (tenant_id, function_code, endpoint_id, enabled,
                 start_time, expire_time,
                 total_limit, used_total, daily_limit, monthly_limit,
                 qps_limit, concurrent_limit,
                 create_time, update_time, deleted)
            VALUES
                (:tenant_id, :function_code, :endpoint_id, true,
                 NULL, NULL,
                 NULL, 0, NULL, NULL,
                 NULL, NULL,
                 :now, :now, false)
        """),
        {
            "tenant_id": tenant_id,
            "function_code": "image_recognize",
            "endpoint_id": endpoint_id,
            "now": now,
        },
    )
    print(f"    ✅ 默认租户 ({tenant_id}) 的 image_recognize 配置已创建")


def main() -> None:
    os.environ.setdefault("ENVIRONMENT", "dev")
    settings = get_settings()
    engine = create_engine(settings.DB_URI)
    now = datetime.now().isoformat(sep=" ", timespec="seconds")

    with engine.begin() as conn:
        truncate_all(conn)
        seed_provider(conn, now)
        seed_endpoint(conn, now)
        seed_tenant_config(conn, now)

    print()
    print("=" * 50)
    print("🎉 cloud_ai 数据重置完成！")
    print()
    print("下一步操作：")
    print("  1. 进入「模型供应商管理」→ 编辑火山引擎 → 填写真实的 API Key")
    print("  2. 进入「模型端点管理」→ 编辑 Doubao 端点 → 确认请求模板是否正确")
    print("  3. 进入「接口测试」页面 → 选 JWT → 即可调用测试")
    print("=" * 50)


if __name__ == "__main__":
    main()
