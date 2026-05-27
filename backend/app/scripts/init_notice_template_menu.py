"""通知模板管理（notice_template）菜单/权限初始化脚本

将通知模板管理菜单插入到 sys_menu 表并分配给角色。

用法:
    cd backend
    python -m app.scripts.init_notice_template_menu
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
                "description": item.get("description", "通知模板管理菜单"),
            },
        )
    )


def _assign_menus(conn: Any, tenant_id: str, menu_ids: list[int]) -> None:
    """将菜单分配给该租户下的所有角色"""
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
                    "SELECT CAST(:tenant_id AS VARCHAR), CAST(:role_id AS INTEGER), CAST(:menu_id AS INTEGER) "
                    "WHERE NOT EXISTS ("
                    "  SELECT 1 FROM sys_role_menus WHERE tenant_id=:tenant_id2 AND role_id=:role_id2 AND menu_id=:menu_id2"
                    ")"
                ),
                {"tenant_id": tenant_id, "role_id": role_id, "menu_id": menu_id,
                 "tenant_id2": tenant_id, "role_id2": role_id, "menu_id2": menu_id},
            )
            cnt += r.rowcount
    if cnt:
        print(f"    新分配 {cnt} 条角色-菜单关联")
    else:
        print(f"    角色-菜单已是最新")


def seed_notice_template_menus(conn: Any, tenant_id: str) -> list[int]:
    """创建通知模板管理菜单树，返回所有创建的菜单ID"""
    created: list[int] = []

    # 查找父菜单：系统管理（route_path = /system）
    parent_id = _scalar(
        conn,
        "select id from sys_menu where tenant_id=:tenant_id and route_path=:route_path",
        {"tenant_id": tenant_id, "route_path": "/system"},
    )
    if not parent_id:
        print("    ⚠️  未找到系统管理菜单，跳过")
        return created

    # ========== 子菜单：通知模板管理 ==========
    menu = _upsert_menu(conn, tenant_id, {
        "name": "通知模板管理",
        "title": "通知模板管理",
        "type": 2, "order": 8,
        "permission": "module_system:notice_template:query",
        "icon": "Notification",
        "route_name": "NoticeTemplate",
        "route_path": "/system/notice-template",
        "component_path": "module_system/notice_template/index",
        "redirect": None, "hidden": False, "keep_alive": True, "always_show": False,
        "parent_id": parent_id,
    })
    created.append(menu)

    # ========== 按钮级权限（type=3） ==========
    button_perms = [
        ("查询通知模板", "module_system:notice_template:query", 1),
        ("新增通知模板", "module_system:notice_template:create", 2),
        ("修改通知模板", "module_system:notice_template:update", 3),
        ("删除通知模板", "module_system:notice_template:delete", 4),
        ("通知模板详情", "module_system:notice_template:detail", 5),
        ("启用停用通知模板", "module_system:notice_template:patch", 6),
    ]
    for name_zh, perm, order in button_perms:
        created.append(
            _upsert_menu(conn, tenant_id, {
                "name": name_zh,
                "title": name_zh,
                "type": 3, "order": order,
                "permission": perm,
                "icon": None,
                "route_name": None, "route_path": f"/__permission/{perm}",
                "component_path": None,
                "redirect": None,
                "hidden": True, "keep_alive": False, "always_show": False,
                "parent_id": menu,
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
            print(f">>> 初始化租户 {tenant_id} 的通知模板管理菜单...")
            menu_ids = seed_notice_template_menus(conn, tenant_id)
            if menu_ids:
                print(f"    创建/更新了 {len(menu_ids)} 个菜单项")
                _assign_menus(conn, tenant_id, menu_ids)
                print(f"    菜单已分配给角色")
            else:
                print(f"    跳过（无变化）")

    print("=== 通知模板管理菜单初始化完成（所有租户）===")


if __name__ == "__main__":
    main()
