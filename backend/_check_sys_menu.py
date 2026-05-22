"""检查 sys_menu 中 cloud_ai 相关菜单的 name 字段"""
import os
os.environ.setdefault("ENVIRONMENT", "dev")

from sqlalchemy import create_engine, text
from app.config.setting import get_settings

settings = get_settings()
engine = create_engine(settings.DB_URI)

with engine.connect() as conn:
    rows = conn.execute(
        text("""
            SELECT id, name, title, type, route_path, parent_id
            FROM sys_menu
            WHERE route_path LIKE '/cloud-ai%'
               OR route_path LIKE '/__permission/cloud_ai%'
            ORDER BY id
        """)
    ).all()

    print(f"cloud_ai 相关菜单共 {len(rows)} 条:\n")
    for r in rows:
        pid = r.parent_id if r.parent_id else "NULL"
        print(f"  id={r.id:>4}  type={r.type}  parent={pid:>5}  name={r.name!r:40}  title={r.title!r:30}  path={r.route_path}")

    print("\n\n=== 检查已有系统菜单 name 是否被误改 ===\n")
    sys_rows = conn.execute(
        text("""
            SELECT id, name, title, type, route_path
            FROM sys_menu
            WHERE route_path NOT LIKE '/cloud-ai%'
              AND route_path NOT LIKE '/__permission/cloud_ai%'
              AND id < 100
            ORDER BY id
            LIMIT 20
        """)
    ).all()

    for r in sys_rows:
        print(f"  id={r.id:>4}  name={r.name!r:40}  title={r.title!r:30}  path={r.route_path}")

engine.dispose()
