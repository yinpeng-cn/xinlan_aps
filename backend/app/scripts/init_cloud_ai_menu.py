"""AI调用治理（cloud_ai 简化版）菜单/权限初始化脚本

按照 Qoder_AI 简化版规格文档第10节生成菜单和18个权限码。

用法:
    cd backend
    python -m app.scripts.init_cloud_ai_menu
"""

from __future__ import annotations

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
                "description": item.get("description", "AI调用治理菜单"),
            },
        )
    )


def _assign_menus(conn: Any, tenant_id: str, menu_ids: list[int]) -> None:
    """将菜单分配给该租户下的所有角色"""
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
                "select 1 from sys_role_menus where role_id=:role_id and menu_id=:menu_id",
                {"role_id": role_id, "menu_id": menu_id},
            )
            if not exists:
                conn.execute(
                    text("insert into sys_role_menus (tenant_id, role_id, menu_id) values (:tenant_id, :role_id, :menu_id)"),
                    {"tenant_id": tenant_id, "role_id": role_id, "menu_id": menu_id},
                )


def seed_cloud_ai_menus(conn: Any, tenant_id: str) -> list[int]:
    """创建AI调用治理菜单树，返回所有创建的菜单ID"""
    created: list[int] = []

    # ========== 顶级目录：AI调用治理 ==========
    root = _upsert_menu(
        conn, tenant_id, {
            "name": "AI调用治理",
            "title": "AI调用治理",
            "type": 1, "order": 14,
            "permission": None,
            "icon": "Bolt",
            "route_name": "CloudAiPlatform",
            "route_path": "/cloud-ai",
            "component_path": None,
            "redirect": "/cloud-ai/providers",
            "hidden": False, "keep_alive": True, "always_show": True,
            "parent_id": None,
        }
    )
    created.append(root)

    # 子菜单列表: (parent, name_zh, route_name, title, path, permission, order, component)
    children_defs = [
        (root, "模型供应商管理",   "CloudAiProviders",       "模型供应商管理",     "/cloud-ai/providers",           "cloud_ai:provider:query",      1, "cloudAi/ProviderList"),
        (root, "模型端点管理",     "CloudAiEndpoints",       "模型端点管理",       "/cloud-ai/endpoints",           "cloud_ai:endpoint:query",      2, "cloudAi/EndpointList"),
        (root, "租户模型配置",     "CloudAiTenantModelConfig","租户模型配置",       "/cloud-ai/tenant-model-configs","cloud_ai:tenant-model-config:query", 3, "cloudAi/TenantModelConfig"),
        (root, "调用方应用管理",   "CloudAiCallerApps",      "调用方应用管理",     "/cloud-ai/caller-apps",         "cloud_ai:caller-app:query",    4, "cloudAi/CallerAppList"),
        (root, "调用日志",         "CloudAiCallLogs",        "调用日志",           "/cloud-ai/call-logs",           "cloud_ai:call-log:query",      5, "cloudAi/CallLogList"),
        (root, "调用日统计",       "CloudAiCallStat",        "调用日统计",         "/cloud-ai/stat",                "cloud_ai:call-stat:query",     6, "cloudAi/CallStatDashboard"),
        (root, "接口测试",         "CloudAiInvokeTest",      "接口测试",           "/cloud-ai/invoke",              "cloud_ai:invoke:test",         7, "cloudAi/InvokeTest"),
    ]
    for parent_id, name_zh, route_name, title, route_path, permission, order, component_path in children_defs:
        created.append(
            _upsert_menu(conn, tenant_id, {
                "name": name_zh, "title": title, "type": 2, "order": order,
                "permission": permission, "icon": "Menu",
                "route_name": route_name, "route_path": route_path,
                "component_path": component_path,
                "redirect": None, "hidden": False, "keep_alive": True, "always_show": False,
                "parent_id": parent_id,
            })
        )

    # ========== 按钮级权限（type=3, hidden） ==========
    # 每个子菜单的按钮权限映射
    button_defs: dict[int, list[str]] = {
        created[1]: [  # 模型供应商管理
            "cloud_ai:provider:create",
            "cloud_ai:provider:update",
            "cloud_ai:provider:delete",
            "cloud_ai:provider:export",
        ],
        created[2]: [  # 模型端点管理
            "cloud_ai:endpoint:create",
            "cloud_ai:endpoint:update",
            "cloud_ai:endpoint:delete",
        ],
        created[3]: [  # 租户模型配置
            "cloud_ai:tenant-model-config:create",
            "cloud_ai:tenant-model-config:update",
            "cloud_ai:tenant-model-config:delete",
        ],
        created[4]: [  # 调用方应用管理
            "cloud_ai:caller-app:create",
            "cloud_ai:caller-app:update",
            "cloud_ai:caller-app:delete",
            "cloud_ai:caller-app:reset-token",
        ],
    }
    for parent_id, perms in button_defs.items():
        for perm in perms:
            created.append(
                _upsert_menu(conn, tenant_id, {
                    "name": perm,
                    "title": perm,
                    "type": 3, "order": 99,
                    "permission": perm,
                    "icon": None,
                    "route_name": None, "route_path": f"/__permission/{perm}",
                    "component_path": None,
                    "redirect": None,
                    "hidden": True, "keep_alive": False, "always_show": False,
                    "parent_id": parent_id,
                })
            )

    return created


def main() -> None:
    os.environ.setdefault("ENVIRONMENT", "dev")
    settings = get_settings()
    engine = create_engine(settings.DB_URI)
    with engine.begin() as conn:
        # 获取第一个启用的租户作为默认租户
        tenant_id = conn.execute(
            text("select tenant_id from sys_tenant where status='0' order by id limit 1")
        ).scalar()
        if not tenant_id:
            print("WARNING: sys_tenant 中没有可用租户，使用默认租户 '1'")
            tenant_id = "1"

        print(f">>> 初始化租户 {tenant_id} 的 AI 调用治理菜单...")
        menu_ids = seed_cloud_ai_menus(conn, tenant_id)
        print(f"    创建/更新了 {len(menu_ids)} 个菜单项")
        _assign_menus(conn, tenant_id, menu_ids)
        print(f"    菜单已分配给角色")

    print("=== AI 调用治理菜单初始化完成 ===")


if __name__ == "__main__":
    main()
