"""分析鑫兰纺织/真爱毛毯的380个菜单构成"""
import os
os.environ.setdefault("ENVIRONMENT", "dev")

from sqlalchemy import create_engine, text
from app.config.setting import get_settings

engine = create_engine(get_settings().DB_URI)
with engine.connect() as conn:
    # 获取默认租户的所有 route_path 作为基准
    default_tid = conn.execute(text(
        "SELECT tenant_id FROM sys_tenant WHERE status='0' ORDER BY id LIMIT 1"
    )).scalar()
    default_paths = conn.execute(
        text("SELECT route_path FROM sys_menu WHERE tenant_id=:tid AND route_path IS NOT NULL"),
        {"tid": default_tid}
    ).fetchall()
    default_path_set = set(r[0] for r in default_paths)
    print(f"默认租户有 {len(default_path_set)} 个非空 route_path")

    for target_tid in ["c9b32428dc6a4f4aa0f269f50c858f60", "5baa1f95a4c24d3f859990feaeaf3a55"]:
        tname = conn.execute(
            text("SELECT name FROM sys_tenant WHERE tenant_id=:tid"), {"tid": target_tid}
        ).scalar()
        total = conn.execute(
            text("SELECT COUNT(*) FROM sys_menu WHERE tenant_id=:tid"), {"tid": target_tid}
        ).scalar()
        
        # 按 route_path 分组统计 (包括 NULL)
        rows = conn.execute(text("""
            SELECT route_path, COUNT(*) as cnt FROM sys_menu WHERE tenant_id=:tid
            GROUP BY route_path ORDER BY cnt DESC LIMIT 20
        """), {"tid": target_tid}).all()
        
        print(f"\n=== {target_tid[:16]}... ({tname}) 共 {total} 个菜单 ===")
        print("按 route_path 分组（前20名最多重复的）:")
        for r in rows:
            rp = r[0] if r[0] else "(NULL)"
            dup_mark = "  *** DUPLICATE ***" if r[1] > 1 else ""
            if r[1] > 1:
                print(f"  route_path={rp}: {r[1]}次{dup_mark}")
        
        # 检查 menu name 重复
        rows2 = conn.execute(text("""
            SELECT name, COUNT(*) as cnt FROM sys_menu WHERE tenant_id=:tid
            GROUP BY name HAVING COUNT(*) > 1 ORDER BY cnt DESC
        """), {"tid": target_tid}).all()
        if rows2:
            print(f"\n  按 name 分组（重复的）:")
            for r in rows2:
                print(f"  name={r[0]}: {r[1]}次")

engine.dispose()
