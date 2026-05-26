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
    """将菜单分配给该租户下的所有角色（含全局角色）"""
    role_ids = [
        row[0]
        for row in conn.execute(
            text("select id from sys_role where (tenant_id=:tenant_id or tenant_id is null) and status='0'"),
            {"tenant_id": tenant_id},
        ).all()
    ]
    cnt = 0
    for role_id in role_ids:
        for menu_id in menu_ids:
            r = conn.execute(
                text(
                    "INSERT INTO sys_role_menus(tenant_id, role_id, menu_id) "
                    "SELECT :tenant_id, :role_id, :menu_id WHERE NOT EXISTS ("
                    "  SELECT 1 FROM sys_role_menus WHERE tenant_id=:tenant_id AND role_id=:role_id AND menu_id=:menu_id"
                    ")"
                ),
                {"tenant_id": tenant_id, "role_id": role_id, "menu_id": menu_id},
            )
            cnt += r.rowcount
    if cnt:
        print(f"    新分配 {cnt} 条角色-菜单关联")
    else:
        print(f"    角色-菜单已是最新")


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
        (root, "调用日志",         "CloudAiCallLogs",        "调用日志",           "/cloud-ai/call-logs",           "cloud_ai:call-log:query",      4, "cloudAi/CallLogList"),
        (root, "调用日统计",       "CloudAiCallStat",        "调用日统计",         "/cloud-ai/stat",                "cloud_ai:call-stat:query",     5, "cloudAi/CallStatDashboard"),
        (root, "接口测试",         "CloudAiInvokeTest",      "接口测试",           "/cloud-ai/invoke",              "cloud_ai:invoke:test",         6, "cloudAi/InvokeTest"),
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
    # 每个子菜单的按钮权限映射（权限码必须与前端 v-hasPerm 指令严格一致）
    button_defs: dict[int, list[tuple[str, str]]] = {
        created[1]: [  # 模型供应商管理
            ("cloud_ai:provider:create", "新增供应商"),
            ("cloud_ai:provider:update", "修改供应商"),
            ("cloud_ai:provider:delete", "删除供应商"),
            ("cloud_ai:provider:export", "导出供应商"),
        ],
        created[2]: [  # 模型端点管理
            ("cloud_ai:endpoint:create", "新增端点"),
            ("cloud_ai:endpoint:update", "修改端点"),
            ("cloud_ai:endpoint:test", "测试端点"),
            ("cloud_ai:endpoint:delete", "删除端点"),
        ],
        created[3]: [  # 租户模型配置
            ("cloud_ai:tenant_model:create", "新增租户模型配置"),
            ("cloud_ai:tenant_model:update", "修改租户模型配置"),
            ("cloud_ai:tenant_model:delete", "删除租户模型配置"),
        ],
    }
    for parent_id, perms in button_defs.items():
        for idx, (perm, cn_name) in enumerate(perms, 1):
            created.append(
                _upsert_menu(conn, tenant_id, {
                    "name": cn_name,
                    "title": cn_name,
                    "type": 3, "order": idx,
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
        # 获取所有启用的租户
        tenant_rows = conn.execute(
            text("select tenant_id from sys_tenant where status='0' order by id")
        ).all()
        tenant_ids = [row[0] for row in tenant_rows] if tenant_rows else ["1"]

        for tenant_id in tenant_ids:
            print(f">>> 初始化租户 {tenant_id} 的 AI 调用治理菜单...")
            menu_ids = seed_cloud_ai_menus(conn, tenant_id)
            print(f"    创建/更新了 {len(menu_ids)} 个菜单项")
            _assign_menus(conn, tenant_id, menu_ids)
            print(f"    菜单已分配给角色")

    print("=== AI 调用治理菜单初始化完成（所有租户）===")


if __name__ == "__main__":
    main()
