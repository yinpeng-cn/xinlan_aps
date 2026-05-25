"""
为系统中每个租户复制系统菜单，并更新角色和角色-菜单关联。

执行步骤:
  1. 为每个目标租户复制源租户的菜单
  2. 更新角色的 tenant_id（如果仍为旧值 '1'）
  3. 创建角色-菜单关联（使用新菜单 ID）
  4. 更新 role_menus 的 tenant_id

用法:
    cd backend
    python -m app.scripts.fix_menu_tenant
"""

from __future__ import annotations

import os
from uuid import uuid4
from collections import defaultdict

from sqlalchemy import create_engine, text

from app.config.setting import get_settings


def fix_all():
    os.environ.setdefault("ENVIRONMENT", "dev")
    settings = get_settings()
    engine = create_engine(settings.DB_URI)

    with engine.begin() as conn:
        # ====== 1. 获取所有启用租户 ======
        rows = conn.execute(
            text("SELECT tenant_id, name FROM sys_tenant WHERE status='0' ORDER BY id")
        ).mappings().all()
        if not rows:
            print("❌ sys_tenant 中没有启用租户")
            return

        all_tenants = {r["tenant_id"]: r["name"] for r in rows}
        tenant_ids = list(all_tenants.keys())
        print(f"[OK] 共 {len(tenant_ids)} 个启用租户:")
        for tid in tenant_ids:
            print(f"   - {tid[:16]}... ({all_tenants[tid]})")

        source_tid = tenant_ids[0]
        print(f"\n[源租户] {source_tid[:16]}... ({all_tenants[source_tid]})")

        tids_to_fix = [t for t in tenant_ids if t != source_tid]
        if not tids_to_fix:
            print("[警告] 只有默认租户，无需处理")
            return

        # ====== 2. 获取源租户的所有菜单 ======
        source_menus = conn.execute(
            text("""
                SELECT id, uuid, status, description,
                       name, type, "order", permission,
                       icon, route_name, route_path, component_path,
                       redirect, hidden, keep_alive, always_show,
                       title, params, affix, parent_id
                FROM sys_menu
                WHERE tenant_id = :tid
                ORDER BY id
            """),
            {"tid": source_tid},
        ).mappings().all()
        print(f"   源租户共有 {len(source_menus)} 个菜单")

        # ====== 3. 处理每个目标租户 ======
        for target_tid in tids_to_fix:
            print(f"{'='*60}")
            print(f">>> 处理租户: {target_tid[:16]}... ({all_tenants[target_tid]})")

            # ---- 3a. 复制菜单 ----
            existing = conn.execute(
                text("SELECT route_path, id, name, permission FROM sys_menu WHERE tenant_id = :tid"),
                {"tid": target_tid},
            ).mappings().all()
            # 路由菜单用 route_path 去重
            existing_paths = {r["route_path"]: r["id"] for r in existing if r["route_path"]}
            # 按钮菜单(route_path=NULL)用 name+permission 去重
            existing_buttons = {}
            for r in existing:
                if not r["route_path"] and r["permission"]:
                    key = (r["name"], r["permission"])
                    existing_buttons[key] = r["id"]

            # old_menu_id → new_menu_id
            id_map: dict[int, int] = {}
            copied = 0

            for src in source_menus:
                rp = src["route_path"]
                if rp and rp in existing_paths:
                    id_map[src["id"]] = existing_paths[rp]
                    continue
                # 按钮菜单(name+permission)去重
                if not rp and src["permission"]:
                    btn_key = (src["name"], src["permission"])
                    if btn_key in existing_buttons:
                        id_map[src["id"]] = existing_buttons[btn_key]
                        continue

                new_parent_id = id_map.get(src["parent_id"]) if src["parent_id"] else None

                # params 列需用 bindparams 单独处理 JSON
                from sqlalchemy import text as sa_text
                new_id = conn.execute(
                    sa_text("""
                        INSERT INTO sys_menu
                        (tenant_id, uuid, status, description, created_time, updated_time,
                         name, type, "order", permission, icon, route_name, route_path,
                         component_path, redirect, hidden, keep_alive, always_show,
                         title, params, affix, parent_id)
                        VALUES
                        (:tenant_id, :uuid, :status, :description, now(), now(),
                         :name, :type, :order, :permission, :icon, :route_name, :route_path,
                         :component_path, :redirect, :hidden, :keep_alive, :always_show,
                         :title, :params, :affix, :parent_id)
                        RETURNING id
                    """).bindparams(
                        params=src["params"] if src["params"] else None,
                    ),
                    {
                        "tenant_id": target_tid,
                        "uuid": uuid4().hex,
                        "status": src["status"],
                        "description": src["description"],
                        "name": src["name"],
                        "type": src["type"],
                        "order": src["order"],
                        "permission": src["permission"],
                        "icon": src["icon"],
                        "route_name": src["route_name"],
                        "route_path": rp,
                        "component_path": src["component_path"],
                        "redirect": src["redirect"],
                        "hidden": src["hidden"],
                        "keep_alive": src["keep_alive"],
                        "always_show": src["always_show"],
                        "title": src["title"],
                        "affix": src["affix"],
                        "parent_id": new_parent_id,
                    },
                ).scalar()

                id_map[src["id"]] = int(new_id)
                copied += 1

            print(f"  复制菜单: {copied} 个 (已有 {len(existing_paths)} 个)")

            # ---- 3b. 获取该租户的用户所关联的角色 ----
            user_roles = conn.execute(
                text("""
                    SELECT DISTINCT ur.role_id
                    FROM sys_user u
                    JOIN sys_user_roles ur ON u.id = ur.user_id
                    WHERE u.tenant_id = :tid
                """),
                {"tid": target_tid},
            ).fetchall()
            role_ids = [int(r[0]) for r in user_roles]
            print(f"  该租户用户关联的角色数: {len(role_ids)}")

            if not role_ids:
                # 尝试查找可能租户ID不正确的角色
                # 跨租户用户的角色可能 tenant_id='1'
                stale_roles = conn.execute(
                    text("""
                        SELECT DISTINCT ur.role_id
                        FROM sys_user u
                        JOIN sys_user_roles ur ON u.id = ur.user_id
                        WHERE u.tenant_id = :tid
                    """),
                    {"tid": target_tid},
                ).fetchall()
                role_ids = [int(r[0]) for r in stale_roles]
                print(f"  二次查询角色数: {len(role_ids)}")

            if role_ids:
                # ---- 3c. 更新角色的 tenant_id ----
                fix_role_tids = 0
                for rid in role_ids:
                    conn.execute(
                        text("""
                            UPDATE sys_role
                            SET tenant_id = :new_tid
                            WHERE id = :rid AND (tenant_id IS NULL OR tenant_id != :new_tid)
                        """),
                        {"new_tid": target_tid, "rid": rid},
                    )
                    fix_role_tids += 1
                print(f"  更新角色 tenant_id: {fix_role_tids} 个")

                # ---- 3d. 更新现有 role_menus 的 tenant_id 并创建新关联 ----
                # 先更新已有 role_menus 关联的 tenant_id
                conn.execute(
                    text("""
                        UPDATE sys_role_menus rm
                        SET tenant_id = :tid
                        FROM sys_role r
                        WHERE rm.role_id = r.id
                          AND r.id = ANY(:role_ids)
                          AND rm.tenant_id IS DISTINCT FROM :tid
                    """),
                    {"tid": target_tid, "role_ids": role_ids},
                )
                role_menu_updated = conn.rowcount if hasattr(conn, 'rowcount') else 0

                # 使用新菜单ID创建角色-菜单关联
                # 先查出已有关联的 (role_id, menu_id) 对
                existing_rm = conn.execute(
                    text("""
                        SELECT role_id, menu_id FROM sys_role_menus
                        WHERE role_id = ANY(:role_ids)
                    """),
                    {"role_ids": role_ids},
                ).fetchall()
                existing_rm_set = {(int(r[0]), int(r[1])) for r in existing_rm}

                # 角色ID可能跨租户相同，需要按目标租户角色重新映射
                new_rm_count = 0
                for rid in role_ids:
                    # 获取该角色关联的所有菜单（不过滤 tenant_id，因为可能仍是旧值 '1'）
                    src_assigned = conn.execute(
                        text("""
                            SELECT rm.menu_id FROM sys_role_menus rm
                            WHERE rm.role_id = :rid
                        """),
                        {"rid": rid},
                    ).fetchall()

                    for src_mid_row in src_assigned:
                        src_mid = int(src_mid_row[0])
                        new_mid = id_map.get(src_mid)
                        if new_mid is None:
                            continue
                        if (rid, new_mid) in existing_rm_set:
                            continue
                        conn.execute(
                            text("""
                                INSERT INTO sys_role_menus (tenant_id, role_id, menu_id)
                                VALUES (:tid, :rid, :mid)
                            """),
                            {"tid": target_tid, "rid": rid, "mid": new_mid},
                        )
                        new_rm_count += 1

                print(f"  更新 role_menus tenant_id: {role_menu_updated} 行")
                print(f"  新增角色-菜单关联: {new_rm_count} 条")

            else:
                print(f"  [警告] 该租户没有关联任何角色，跳过角色相关处理")

    print(f"\n{'='*60}")
    print("[完成] 所有租户处理完成")
    print("现在可以重新登录测试，如果仍有问题请反馈具体报错")


if __name__ == "__main__":
    fix_all()
