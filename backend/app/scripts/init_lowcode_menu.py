"""低代码平台（Node-RED）菜单初始化脚本

在系统菜单中创建「低代码平台」目录及「Node-RED」子菜单，
并自动分配给所有启用租户的角色。

用法:
    cd backend
    python -m app.scripts.init_lowcode_menu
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
                "description": item.get("description", "低代码平台菜单"),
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
            exists = conn.execute(
                text("SELECT 1 FROM sys_role_menus WHERE tenant_id=:t AND role_id=:r AND menu_id=:m"),
                {"t": tenant_id, "r": role_id, "m": menu_id},
            ).scalar()
            if not exists:
                conn.execute(
                    text("INSERT INTO sys_role_menus(tenant_id, role_id, menu_id) VALUES(:t, :r, :m)"),
                    {"t": tenant_id, "r": role_id, "m": menu_id},
                )
                cnt += 1
    if cnt:
        print(f"    新分配 {cnt} 条角色-菜单关联")
    else:
        print(f"    角色-菜单已是最新")


def seed_lowcode_menus(conn: Any, tenant_id: str) -> list[int]:
    """创建低代码平台菜单树，返回所有创建的菜单ID"""
    created: list[int] = []

    # ========== 顶级目录：低代码平台 ==========
    root = _upsert_menu(
        conn, tenant_id, {
            "name": "低代码平台",
            "title": "低代码平台",
            "type": 1, "order": 20,
            "permission": None,
            "icon": "SetUp",
            "route_name": "LowcodePlatform",
            "route_path": "/lowcode",
            "component_path": None,
            "redirect": None,
            "hidden": False, "keep_alive": False, "always_show": True,
            "parent_id": None,
        }
    )
    created.append(root)

    # ========== 子菜单：Node-RED ==========
    nodered_id = _upsert_menu(
        conn, tenant_id, {
            "name": "Node-RED",
            "title": "Node-RED",
            "type": 2, "order": 1,
            "permission": "lowcode:nodered:view",
            "icon": "Connection",
            "route_name": "NodeRed",
            "route_path": "/lowcode/nodered",
            "component_path": "lowcode/nodered/index",
            "redirect": None,
            "hidden": False, "keep_alive": False, "always_show": False,
            "parent_id": root,
        }
    )
    created.append(nodered_id)

    return created


def seed_lowcode_params(conn: Any) -> None:
    """创建低代码平台相关系统参数（Node-RED地址等）"""
    params = [
        {
            "config_name": "Node-RED服务地址",
            "config_key": "nodered_url",
            "config_value": "http://192.168.1.188:1880",
            "description": "Node-RED低代码平台的访问地址，用于iframe嵌入",
        },
        {
            "config_name": "Node-RED账号",
            "config_key": "nodered_username",
            "config_value": "admin",
            "description": "Node-RED低代码平台的登录账号",
        },
        {
            "config_name": "Node-RED密码",
            "config_key": "nodered_password",
            "config_value": "ty2025",
            "description": "Node-RED低代码平台的登录密码",
        },
    ]
    for p in params:
        existing = _scalar(
            conn,
            "select id from sys_param where config_key=:key",
            {"key": p["config_key"]},
        )
        if existing:
            print(f"    系统参数 '{p['config_key']}' 已存在 (id={existing})，跳过创建")
            continue
        conn.execute(
            text("""
                insert into sys_param
                (uuid, status, description, created_time, updated_time,
                 config_name, config_key, config_value, config_type)
                values
                (:uuid, '0', :description, now(), now(),
                 :config_name, :config_key, :config_value, true)
            """),
            {**p, "uuid": uuid4().hex},
        )
        print(f"    系统参数 '{p['config_key']}' 创建成功（值：{p['config_value']}）")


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
            print(f">>> 初始化租户 {tenant_id} 的低代码平台菜单...")
            menu_ids = seed_lowcode_menus(conn, tenant_id)
            print(f"    创建/更新了 {len(menu_ids)} 个菜单项")
            _assign_menus(conn, tenant_id, menu_ids)
            print(f"    菜单已分配给角色")

    print("=== 低代码平台菜单初始化完成（所有租户）===")

    # 初始化系统参数（Node-RED地址等）
    with engine.begin() as conn:
        print(">>> 初始化低代码平台系统参数...")
        seed_lowcode_params(conn)

    print("=== 低代码平台全部初始化完成 ===")


if __name__ == "__main__":
    main()
