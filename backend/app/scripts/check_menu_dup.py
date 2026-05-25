"""检查各租户重复菜单情况"""
import os
os.environ.setdefault("ENVIRONMENT", "dev")

from sqlalchemy import create_engine, text
from app.config.setting import get_settings

engine = create_engine(get_settings().DB_URI)
with engine.connect() as conn:
    # 各租户菜单数量
    rows = conn.execute(text("""
        SELECT m.tenant_id, count(m.id) as menu_count, t.name as tenant_name
        FROM sys_menu m
        LEFT JOIN sys_tenant t ON m.tenant_id = t.tenant_id
        GROUP BY m.tenant_id, t.name
        ORDER BY m.tenant_id
    """)).all()
    print("=== 各租户菜单数量 ===")
    for r in rows:
        tid = r[0][:16] if r[0] else "None"
        tname = r[2] or "未知"
        print(f"  租户 {tid}... ({tname}): {r[1]} 个菜单")

    # 默认租户中AI菜单的重复情况
    default_tid = conn.execute(text(
        "SELECT tenant_id FROM sys_tenant WHERE status='0' ORDER BY id LIMIT 1"
    )).scalar()
    print(f"\n=== 默认租户({default_tid[:16]}...) AI菜单 ===")
    rows2 = conn.execute(text("""
        SELECT route_path, COUNT(*) as cnt
        FROM sys_menu WHERE tenant_id = :tid AND route_path LIKE '/cloud-ai%'
        GROUP BY route_path HAVING COUNT(*) > 1
    """), {"tid": default_tid}).all()
    if rows2:
        for r in rows2:
            print(f"  重复: route_path={r[0]}, count={r[1]}")
    else:
        print("  AI菜单无重复")

    total = conn.execute(text(
        "SELECT COUNT(*) FROM sys_menu WHERE tenant_id=:tid AND route_path LIKE '/cloud-ai%'"
    ), {"tid": default_tid}).scalar()
    print(f"  AI菜单总数: {total}")

    # 目标租户中AI菜单的重复情况
    for target_tid in ["c9b32428dc6a4f4aa0f269f50c858f60", "5baa1f95a4c24d3f859990feaeaf3a55"]:
        rows3 = conn.execute(text("""
            SELECT route_path, COUNT(*) as cnt
            FROM sys_menu WHERE tenant_id = :tid AND route_path LIKE '/cloud-ai%'
            GROUP BY route_path HAVING COUNT(*) > 1
        """), {"tid": target_tid}).all()
        total2 = conn.execute(text(
            "SELECT COUNT(*) FROM sys_menu WHERE tenant_id=:tid AND route_path LIKE '/cloud-ai%'"
        ), {"tid": target_tid}).scalar()
        tname = conn.execute(text("SELECT name FROM sys_tenant WHERE tenant_id=:tid"), {"tid": target_tid}).scalar()
        print(f"\n=== {target_tid[:16]}... ({tname}) AI菜单 ===")
        if rows3:
            for r in rows3:
                print(f"  重复: route_path={r[0]}, count={r[1]}")
        else:
            print("  AI菜单无重复")
        print(f"  AI菜单总数: {total2}")
        
    # 检查所有 tenant_id='1' 的菜单
    rows4 = conn.execute(text("""
        SELECT tenant_id, count(*) as cnt FROM sys_menu WHERE tenant_id='1'
        GROUP BY tenant_id
    """)).all()
    print(f"\n=== tenant_id='1' 的菜单数量: {rows4[0][1] if rows4 else 0} ===")

engine.dispose()
