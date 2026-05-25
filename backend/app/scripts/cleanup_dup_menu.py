"""
清理目标租户中重复的按钮级菜单（route_path=NULL 被重复创建）

问题根因: fix_menu_tenant.py 的路由去重只检查非空 route_path，
导致 route_path=NULL 的按钮权限(type=3)每次运行都会重复插入。

执行步骤:
  1. 对每个目标租户，按 name+permission 分组找出重复的按钮菜单
  2. 保留每组中最小的 id，删除其余
  3. 更新 sys_role_menus 中被删除的 menu_id 指向保留的 id

用法:
    cd backend
    python -m app.scripts.cleanup_dup_menu
"""
from __future__ import annotations

import os

from sqlalchemy import create_engine, text

from app.config.setting import get_settings


def main() -> None:
    os.environ.setdefault("ENVIRONMENT", "dev")
    engine = create_engine(get_settings().DB_URI)

    with engine.begin() as conn:
        # ====== 1. 获取所有租户 ======
        rows = conn.execute(
            text("SELECT tenant_id, name FROM sys_tenant WHERE status='0' ORDER BY id")
        ).mappings().all()
        all_tenants = {r["tenant_id"]: r["name"] for r in rows}
        tenant_ids = list(all_tenants.keys())
        source_tid = tenant_ids[0]
        tids_to_fix = [t for t in tenant_ids if t != source_tid]

        print(f"[源租户] {source_tid[:16]}... ({all_tenants[source_tid]}) - 保留不动")

        target_names = {"c9b32428dc6a4f4aa0f269f50c858f60": "鑫兰纺织",
                        "5baa1f95a4c24d3f859990feaeaf3a55": "真爱毛毯"}

        for target_tid in tids_to_fix:
            tname = all_tenants.get(target_tid, "未知")
            print(f"\n{'='*60}")
            print(f">>> 处理租户: {target_tid[:16]}... ({tname})")

            # 查找 route_path=NULL 且出现多次的按钮菜单
            dup_rows = conn.execute(text("""
                SELECT a.name, a.permission, a.type,
                       array_agg(a.id ORDER BY a.id) as ids,
                       COUNT(*) as cnt
                FROM sys_menu a
                WHERE a.tenant_id = :tid AND a.route_path IS NULL
                GROUP BY a.name, a.permission, a.type
                HAVING COUNT(*) > 1
                ORDER BY a.name
            """), {"tid": target_tid}).mappings().all()

            if not dup_rows:
                print("  [OK] 无重复的按钮菜单")
                continue

            total_deleted = 0
            total_updated_rm = 0

            for row in dup_rows:
                ids = row["ids"]  # sorted ASC
                keep_id = ids[0]  # 保留最小的 id
                delete_ids = ids[1:]  # 其余删除

                # 更新 role_menus：将 delete_ids 指向 keep_id
                for old_id in delete_ids:
                    updated = conn.execute(
                        text("""
                            UPDATE sys_role_menus
                            SET menu_id = :new_id
                            WHERE menu_id = :old_id
                        """),
                        {"new_id": keep_id, "old_id": old_id},
                    ).rowcount
                    total_updated_rm += updated

                # 删除重复的菜单
                conn.execute(
                    text("DELETE FROM sys_menu WHERE id = ANY(:ids) AND tenant_id = :tid"),
                    {"ids": delete_ids, "tid": target_tid},
                )
                total_deleted += len(delete_ids)
                print(f"    [清理] {row['name']}(perm={row['permission']}): "
                      f"保留 id={keep_id}, 删除 ids={delete_ids}")

            print(f"\n  [完成] 共删除 {total_deleted} 个重复菜单, 更新 {total_updated_rm} 条角色-菜单关联")

    print(f"\n{'='*60}")
    print("[完成] 所有租户的重复菜单清理完成")


if __name__ == "__main__":
    main()
