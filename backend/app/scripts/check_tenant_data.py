"""检查各租户的角色和菜单关联数量"""
import os
os.environ.setdefault("ENVIRONMENT", "dev")

from sqlalchemy import create_engine, text
from app.config.setting import get_settings

engine = create_engine(get_settings().DB_URI)
with engine.connect() as conn:
    print("=== 各租户角色数量 ===")
    rows = conn.execute(
        text("""
            SELECT r.tenant_id, count(r.id) as role_count, t.name as tenant_name
            FROM sys_role r
            LEFT JOIN sys_tenant t ON r.tenant_id = t.tenant_id
            GROUP BY r.tenant_id, t.name
            ORDER BY r.tenant_id
        """)
    ).all()
    for r in rows:
        tid = r.tenant_id[:12] if r.tenant_id else 'None'
        tname = r.tenant_name or '未知'
        print(f"  租户 {tid}... ({tname}): {r.role_count} 个角色")

    print("\n=== 各租户菜单数量 ===")
    rows = conn.execute(
        text("""
            SELECT m.tenant_id, count(m.id) as menu_count, t.name as tenant_name
            FROM sys_menu m
            LEFT JOIN sys_tenant t ON m.tenant_id = t.tenant_id
            GROUP BY m.tenant_id, t.name
            ORDER BY m.tenant_id
        """)
    ).all()
    for r in rows:
        tid = r.tenant_id[:12] if r.tenant_id else 'None'
        tname = r.tenant_name or '未知'
        print(f"  租户 {tid}... ({tname}): {r.menu_count} 个菜单")

    print("\n=== 各租户角色-菜单关联数量 ===")
    rows = conn.execute(
        text("""
            SELECT rm.tenant_id, count(rm.id) as rm_count, t.name as tenant_name
            FROM sys_role_menus rm
            LEFT JOIN sys_tenant t ON rm.tenant_id = t.tenant_id
            GROUP BY rm.tenant_id, t.name
            ORDER BY rm.tenant_id
        """)
    ).all()
    for r in rows:
        tid = r.tenant_id[:12] if r.tenant_id else 'None'
        tname = r.tenant_name or '未知'
        print(f"  租户 {tid}... ({tname}): {r.rm_count} 条关联")

engine.dispose()
