"""通用云端管理中台 - 初始化脚本（菜单、字典、权限）

用法:
    cd backend
    python -m app.scripts.init_cloud_admin
"""

from __future__ import annotations

import asyncio
import os
from uuid import uuid4
from typing import Any

from sqlalchemy import create_engine, text

from app.config.setting import get_settings


def _scalar(conn: Any, sql: str, params: dict | None = None) -> Any:
    return conn.execute(text(sql), params or {}).scalar()


def _upsert_menu(conn: Any, tenant_id: str, item: dict) -> int:
    """如果同路径菜单已存在则更新，否则插入，返回 menu id"""
    existing = _scalar(
        conn,
        "select id from sys_menu where tenant_id=:tenant_id and route_path=:route_path",
        {"tenant_id": tenant_id, "route_path": item["route_path"]},
    )
    if existing:
        conn.execute(
            text("""
                update sys_menu
                set name=:name, title=:title, type=:type, "order"=:order,
                    permission=:permission, icon=:icon, route_name=:route_name,
                    component_path=:component_path, redirect=:redirect,
                    hidden=:hidden, keep_alive=:keep_alive, always_show=:always_show,
                    parent_id=:parent_id, status='0', updated_time=now()
                where id=:id
            """),
            {**item, "tenant_id": tenant_id, "id": existing},
        )
        return int(existing)

    return int(
        _scalar(
            conn,
            """
            insert into sys_menu
            (tenant_id, uuid, status, description, created_time, updated_time, name, type,
             "order", permission, icon, route_name, route_path, component_path, redirect,
             hidden, keep_alive, always_show, title, params, affix, parent_id)
            values
             (:tenant_id, :uuid, '0', :description, now(), now(),
             :name, :type, :order, :permission, :icon, :route_name, :route_path,
             :component_path, :redirect, :hidden, :keep_alive, :always_show, :title,
             '[]'::json, false, :parent_id)
            returning id
            """,
            {
                **item,
                "tenant_id": tenant_id,
                "uuid": uuid4().hex,
                "description": item.get("description", "云端管理平台菜单"),
            },
        )
    )


def _insert_if_missing(conn: Any, table: str, tenant_id: str, key: str, value: str, data: dict) -> None:
    exists = _scalar(conn, f"select id from {table} where {key}=:value", {"value": value})
    if exists:
        return
    columns = [k for k in data.keys()]
    values = [f":{name}" for name in data.keys()]
    conn.execute(
        text(f"insert into {table} ({', '.join(columns)}) values ({', '.join(values)})"),
        {**data},
    )


def _assign_menus(conn: Any, tenant_id: str, menu_ids: list[int]) -> None:
    role_ids = [
        row[0]
        for row in conn.execute(
            text("select id from sys_role where tenant_id=:tenant_id or tenant_id is null"),
            {"tenant_id": tenant_id},
        ).all()
    ]
    for role_id in role_ids:
        for menu_id in menu_ids:
            exists = _scalar(
                conn,
                "select 1 from sys_role_menus where tenant_id=:tenant_id and role_id=:role_id and menu_id=:menu_id",
                {"tenant_id": tenant_id, "role_id": role_id, "menu_id": menu_id},
            )
            if not exists:
                conn.execute(
                    text("insert into sys_role_menus (tenant_id, role_id, menu_id) values (:tenant_id, :role_id, :menu_id)"),
                    {"tenant_id": tenant_id, "role_id": role_id, "menu_id": menu_id},
                )


def _upsert_dict_type(conn: Any, dict_name: str, dict_type: str) -> int:
    """插入或获取字典类型，返回 dict_type_id"""
    existing = _scalar(conn, "select id from sys_dict_type where dict_type=:dict_type", {"dict_type": dict_type})
    if existing:
        return int(existing)
    return int(
        _scalar(
            conn,
            """
            insert into sys_dict_type (tenant_id, uuid, status, description, created_time, updated_time, dict_name, dict_type)
            values ('1', :uuid, '0', :description, now(), now(), :dict_name, :dict_type)
            returning id
            """,
            {"dict_name": dict_name, "dict_type": dict_type, "uuid": uuid4().hex,
             "description": f"云端管理平台-{dict_name}"},
        )
    )


def _upsert_dict_data(
    conn: Any, dict_type_id: int, dict_type: str,
    dict_label: str, dict_value: str,
    dict_sort: int = 0, list_class: str | None = None, is_default: bool = False,
) -> None:
    """插入字典数据（如果同类型+同值不存在）"""
    existing = _scalar(
        conn,
        "select id from sys_dict_data where dict_type=:dict_type and dict_value=:dict_value",
        {"dict_type": dict_type, "dict_value": dict_value},
    )
    if existing:
        return
    conn.execute(
        text(
            """
            insert into sys_dict_data
            (tenant_id, uuid, status, description, created_time, updated_time,
             dict_sort, dict_label, dict_value, css_class, list_class, is_default, dict_type, dict_type_id)
            values
             ('1', :uuid, '0', '', now(), now(),
              :dict_sort, :dict_label, :dict_value, '', :list_class, :is_default, :dict_type, :dict_type_id)
            """
        ),
        {
            "uuid": uuid4().hex,
            "dict_sort": dict_sort,
            "dict_label": dict_label,
            "dict_value": dict_value,
            "list_class": list_class or "",
            "is_default": is_default,
            "dict_type": dict_type,
            "dict_type_id": dict_type_id,
        },
    )


def seed_cloud_menus(conn: Any, tenant_id: str) -> list[int]:
    """创建云端管理平台菜单树，返回所有创建的菜单ID"""
    created: list[int] = []

    # ========== 顶级目录：AI中台 ==========
    ai_root = _upsert_menu(
        conn, tenant_id, {
            "name": "AI中台",
            "title": "AI中台",
            "type": 1, "order": 11,
            "permission": None,
            "icon": "Bolt",
            "route_name": "AiPlatform",
            "route_path": "/admin/ai",
            "component_path": None,
            "redirect": "/admin/ai/providers",
            "hidden": False, "keep_alive": True, "always_show": True,
            "parent_id": None,
        }
    )
    created.append(ai_root)

    ai_children = [
        # (parent, name_zh, route_name_en, title, path, permission, order, component)
        (ai_root, "模型供应商",     "AiProviders",        "模型供应商管理",     "/admin/ai/providers",        "ai:provider:list",      1, "cloud_admin/ai/providers/index"),
        (ai_root, "模型凭据",       "AiCredentials",       "模型凭据管理",       "/admin/ai/credentials",      "ai:credential:list",    2, "cloud_admin/ai/credentials/index"),
        (ai_root, "模型注册",       "AiModels",            "模型注册管理",       "/admin/ai/models",           "ai:model:list",         3, "cloud_admin/ai/models/index"),
        (ai_root, "模型版本",       "AiModelVersions",     "模型版本管理",       "/admin/ai/model-versions",   "ai:model-version:list", 4, "cloud_admin/ai/model-versions/index"),
        (ai_root, "模型能力",       "AiCapabilities",      "模型能力管理",       "/admin/ai/capabilities",     "ai:capability:list",    5, "cloud_admin/ai/capabilities/index"),
        (ai_root, "模型端点",       "AiEndpoints",         "模型端点管理",       "/admin/ai/endpoints",        "ai:endpoint:list",      6, "cloud_admin/ai/endpoints/index"),
        (ai_root, "配置方案",       "AiConfigProfiles",    "模型配置方案",       "/admin/ai/config-profiles",  "ai:config-profile:list",7, "cloud_admin/ai/config-profiles/index"),
        (ai_root, "路由策略",       "AiRoutePolicies",     "路由策略管理",       "/admin/ai/route-policies",   "ai:route-policy:list",  8, "cloud_admin/ai/route-policies/index"),
        (ai_root, "提示词模板",     "AiPromptTemplates",   "提示词模板",         "/admin/ai/prompt-templates", "ai:prompt-template:list",9, "cloud_admin/ai/prompt-templates/index"),
        (ai_root, "AI任务",         "AiTasks",             "AI任务管理",         "/admin/ai/tasks",            "ai:task:list",          10, "cloud_admin/ai/tasks/index"),
        (ai_root, "调用限制规则",   "AiLimitRules",        "调用限制规则",       "/admin/ai/limit-rules",      "ai:limit-rule:list",    11, "cloud_admin/ai/limit-rules/index"),
        (ai_root, "调用用量",       "AiLimitUsages",       "调用用量查询",       "/admin/ai/limit-usages",     "ai:limit-usage:list",   12, "cloud_admin/ai/limit-usages/index"),
        (ai_root, "拦截日志",       "AiLimitBlockLogs",    "拦截日志",           "/admin/ai/limit-block-logs", "ai:limit-block-log:list",13, "cloud_admin/ai/limit-block-logs/index"),
        (ai_root, "请求日志",       "AiRequestLogs",       "请求日志",           "/admin/ai/request-logs",     "ai:request-log:list",   14, "cloud_admin/ai/request-logs/index"),
        (ai_root, "模型调用明细",   "AiCallLogs",          "模型调用明细",       "/admin/ai/call-logs",        "ai:call-log:list",      15, "cloud_admin/ai/call-logs/index"),
        (ai_root, "模型日统计",     "AiCallStats",         "模型日统计",         "/admin/ai/call-stats",       "ai:call-stat:list",     16, "cloud_admin/ai/call-stats/index"),
    ]
    for parent_id, name_zh, route_name_en, title, route_path, permission, order, component_path in ai_children:
        created.append(
            _upsert_menu(conn, tenant_id, {
                "name": name_zh, "title": title, "type": 2, "order": order,
                "permission": permission, "icon": "Menu",
                "route_name": route_name_en, "route_path": route_path,
                "component_path": component_path,
                "redirect": None, "hidden": False, "keep_alive": True, "always_show": False,
                "parent_id": parent_id,
            })
        )

    # ========== 顶级目录：API中台 ==========
    api_root = _upsert_menu(
        conn, tenant_id, {
            "name": "API中台",
            "title": "API中台",
            "type": 1, "order": 12,
            "permission": None,
            "icon": "Connection",
            "route_name": "ApiPlatform",
            "route_path": "/admin/api",
            "component_path": None,
            "redirect": "/admin/api/consumer-apps",
            "hidden": False, "keep_alive": True, "always_show": True,
            "parent_id": None,
        }
    )
    created.append(api_root)

    api_children = [
        # (parent, name_zh, route_name_en, title, path, permission, order, component)
        (api_root, "调用方应用",       "ApiConsumerApps",         "调用方应用管理",   "/admin/api/consumer-apps",         "api:consumer-app:list",      1, "cloud_admin/api/consumer-apps/index"),
        (api_root, "Token管理",        "ApiConsumerTokens",       "Token管理",        "/admin/api/consumer-tokens",       "api:consumer-token:list",    2, "cloud_admin/api/consumer-tokens/index"),
        (api_root, "授权范围",         "ApiConsumerScopes",       "租户授权范围",     "/admin/api/consumer-scopes",       "api:consumer-scope:list",    3, "cloud_admin/api/consumer-scopes/index"),
        (api_root, "调用方权限",       "ApiConsumerPermissions",  "调用方权限",       "/admin/api/consumer-permissions",  "api:consumer-permission:list",4, "cloud_admin/api/consumer-permissions/index"),
        (api_root, "外部接口",         "ApiIntegrationConfigs",   "外部接口配置",     "/admin/api/integration-configs",   "api:integration:list",       5, "cloud_admin/api/integration-configs/index"),
        (api_root, "接口凭据",         "ApiIntegrationCredentials","外部接口凭据",     "/admin/api/integration-credentials","api:integration:list",      6, "cloud_admin/api/integration-credentials/index"),
        (api_root, "调用日志",         "ApiCallLogs",             "外部接口调用日志", "/admin/api/call-logs",             "api:call-log:list",          7, "cloud_admin/api/call-logs/index"),
        (api_root, "日统计",           "ApiCallStats",            "外部接口日统计",   "/admin/api/call-stats",            "api:call-stat:list",         8, "cloud_admin/api/call-stats/index"),
        (api_root, "回调事件",         "ApiCallbackEvents",       "回调事件管理",     "/admin/api/callback-events",       "api:callback-event:list",    9, "cloud_admin/api/callback-events/index"),
    ]
    for parent_id, name_zh, route_name_en, title, route_path, permission, order, component_path in api_children:
        created.append(
            _upsert_menu(conn, tenant_id, {
                "name": name_zh, "title": title, "type": 2, "order": order,
                "permission": permission, "icon": "Menu",
                "route_name": route_name_en, "route_path": route_path,
                "component_path": component_path,
                "redirect": None, "hidden": False, "keep_alive": True, "always_show": False,
                "parent_id": parent_id,
            })
        )

    # ========== 顶级目录：云端运维 ==========
    cloud_root = _upsert_menu(
        conn, tenant_id, {
            "name": "云端运维",
            "title": "云端运维",
            "type": 1, "order": 13,
            "permission": None,
            "icon": "Cloud",
            "route_name": "CloudOps",
            "route_path": "/admin/cloud",
            "component_path": None,
            "redirect": "/admin/cloud/alerts",
            "hidden": False, "keep_alive": True, "always_show": True,
            "parent_id": None,
        }
    )
    created.append(cloud_root)

    cloud_children = [
        # (parent, name_zh, route_name_en, title, path, permission, order, component)
        (cloud_root, "告警事件", "CloudAlerts", "告警事件", "/admin/cloud/alerts", "cloud:alert:list", 1, "cloud_admin/cloud/alerts/index"),
        (cloud_root, "业务审计", "CloudAudits", "业务审计", "/admin/cloud/audits", "cloud:audit:list", 2, "cloud_admin/cloud/audits/index"),
        (cloud_root, "资源配额", "CloudQuotas", "租户资源配额", "/admin/cloud/quotas", "cloud:quota:list", 3, "cloud_admin/cloud/quotas/index"),
    ]
    for parent_id, name_zh, route_name_en, title, route_path, permission, order, component_path in cloud_children:
        created.append(
            _upsert_menu(conn, tenant_id, {
                "name": name_zh, "title": title, "type": 2, "order": order,
                "permission": permission, "icon": "Menu",
                "route_name": route_name_en, "route_path": route_path,
                "component_path": component_path,
                "redirect": None, "hidden": False, "keep_alive": True, "always_show": False,
                "parent_id": parent_id,
            })
        )

    # ========== 按钮级权限（type=3, hidden） ==========
    button_permissions = [
        # AI中台权限
        "ai:provider:create", "ai:provider:update",
        "ai:credential:create", "ai:credential:update",
        "ai:model:create", "ai:model:update",
        "ai:model-version:create", "ai:model-version:update",
        "ai:capability:create", "ai:capability:update",
        "ai:endpoint:create", "ai:endpoint:update",
        "ai:config-profile:create", "ai:config-profile:update",
        "ai:route-policy:create", "ai:route-policy:update",
        "ai:prompt-template:create", "ai:prompt-template:update",
        "ai:task:detail", "ai:task:cancel",
        "ai:image-generate:create", "ai:image-recognize:create",
        "ai:limit-rule:create", "ai:limit-rule:update",
        # API中台权限
        "api:consumer-app:create", "api:consumer-app:update",
        "api:consumer-token:create", "api:consumer-token:revoke",
        "api:consumer-scope:create",
        "api:consumer-permission:create",
        "api:integration:create", "api:integration:update",
        # 云端运维权限
        "cloud:alert:process",
    ]
    for permission in button_permissions:
        created.append(
            _upsert_menu(conn, tenant_id, {
                "name": permission,
                "title": permission,
                "type": 3, "order": 99,
                "permission": permission,
                "icon": None,
                "route_name": None, "route_path": f"/__permission/{permission}",
                "component_path": None,
                "redirect": None,
                "hidden": True, "keep_alive": False, "always_show": False,
                "parent_id": ai_root if permission.startswith("ai:") else (
                    api_root if permission.startswith("api:") else cloud_root
                ),
            })
        )

    return created


def seed_cloud_dicts(conn: Any) -> None:
    """创建云端管理平台相关字典类型和数据"""

    dict_defs: list[tuple[str, str, list[tuple[str, str, str, bool]]]] = [
        # (dict_name, dict_type, [(label, value, list_class, is_default), ...])
        ("云端启用状态", "cloud_enable_status", [
            ("启用", "enabled", "success", True),
            ("停用", "disabled", "danger", False),
        ]),
        ("AI任务状态", "ai_task_status", [
            ("已创建", "created", "info", False),
            ("已排队", "queued", "primary", False),
            ("运行中", "running", "warning", False),
            ("已完成", "completed", "success", False),
            ("已失败", "failed", "danger", False),
            ("已取消", "cancelled", "info", False),
        ]),
        ("AI任务类型", "ai_task_type", [
            ("图片生成", "image_generate", "primary", False),
            ("图片识别", "image_recognize", "success", False),
            ("文本生成", "text_generate", "warning", False),
            ("向量计算", "vector_compute", "info", False),
            ("OCR识别", "ocr_recognize", "danger", False),
        ]),
        ("调用限制周期", "ai_limit_period_type", [
            ("秒", "second", "", False),
            ("分钟", "minute", "", False),
            ("小时", "hour", "", False),
            ("天", "day", "primary", True),
            ("月", "month", "", False),
            ("年", "year", "", False),
        ]),
        ("告警等级", "cloud_alert_level", [
            ("提示", "info", "info", False),
            ("警告", "warning", "warning", True),
            ("严重", "critical", "danger", False),
            ("紧急", "emergency", "danger", False),
        ]),
        ("告警状态", "cloud_alert_status", [
            ("待处理", "open", "warning", True),
            ("处理中", "processing", "primary", False),
            ("已解决", "resolved", "success", False),
            ("已关闭", "closed", "info", False),
            ("已忽略", "ignored", "info", False),
        ]),
        ("Token状态", "api_token_status", [
            ("有效", "active", "success", True),
            ("已吊销", "revoked", "danger", False),
            ("已过期", "expired", "info", False),
        ]),
        ("调用限制范围", "ai_limit_scope", [
            ("全局", "global", "primary", False),
            ("租户", "tenant", "success", True),
            ("调用方", "consumer_app", "warning", False),
            ("Token", "consumer_token", "info", False),
        ]),
    ]

    for dict_name, dict_type, items in dict_defs:
        type_id = _upsert_dict_type(conn, dict_name, dict_type)
        for idx, (label, value, list_class, is_default) in enumerate(items):
            _upsert_dict_data(conn, type_id, dict_type, label, value, idx + 1, list_class, is_default)


def main() -> None:
    os.environ.setdefault("ENVIRONMENT", "dev")
    settings = get_settings()
    engine = create_engine(settings.DB_URI)
    with engine.begin() as conn:
        # 获取所有启用的租户
        tenant_ids = [
            row[0]
            for row in conn.execute(
                text("select tenant_id from sys_tenant where status='0' order by id")
            ).all()
        ]
        if not tenant_ids:
            print("WARNING: sys_tenant 中没有可用租户，使用默认租户 '1'")
            tenant_ids = ["1"]

        # 先初始化字典
        print(">>> 初始化云端管理平台字典数据...")
        seed_cloud_dicts(conn)

        for tenant_id in tenant_ids:
            print(f">>> 初始化租户 {tenant_id} 的菜单...")
            menu_ids = seed_cloud_menus(conn, tenant_id)
            print(f"    创建了 {len(menu_ids)} 个菜单项")
            _assign_menus(conn, tenant_id, menu_ids)
            print(f"    菜单已分配给角色")

    print("=== 云端管理平台初始化完成 ===")


if __name__ == "__main__":
    main()
