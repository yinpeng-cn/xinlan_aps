import asyncio
import sys
sys.path.insert(0, '.')

from app.core.database import async_db_session
from sqlalchemy import text

async def main():
    async with async_db_session() as db:
        # 先查表结构
        r0 = await db.execute(text("PRAGMA table_info(sys_menu)"))
        cols = [x[1] for x in r0.fetchall()]
        print(f"sys_menu columns: {cols}")
        
        # 查询排程相关菜单权限
        r = await db.execute(text(
            "SELECT id, title, permission, type FROM sys_menu WHERE permission LIKE '%schedule%' OR title LIKE '%排程%' ORDER BY id"
        ))
        rows = r.fetchall()
        print("\n=== 排程相关菜单 ===")
        for row in rows:
            print(f"id={row[0]}, title={row[1]}, permission={row[2]}, type={row[3]}")
        
        # 查询 admin 用户角色
        r2 = await db.execute(text("SELECT role_id FROM sys_user_roles WHERE user_id=1"))
        role_ids = [x[0] for x in r2.fetchall()]
        print(f"\nadmin user role_ids: {role_ids}")
        
        # 查询角色对应的菜单权限
        if role_ids:
            r3 = await db.execute(text(
                f"SELECT m.permission FROM sys_role_menus rm JOIN sys_menu m ON rm.menu_id=m.id "
                f"WHERE rm.role_id IN ({','.join(str(x) for x in role_ids)}) AND m.permission LIKE '%schedule%'"
            ))
            perms = [x[0] for x in r3.fetchall()]
            print(f"admin schedule permissions: {perms}")

asyncio.run(main())
