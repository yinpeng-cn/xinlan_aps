"""检查云端管理平台菜单数据"""
import asyncio
import asyncpg

DB_CONFIG = {
    "user": "admin",
    "password": "admin123",
    "database": "middleground",
    "host": "192.168.1.188",
    "port": 5432,
}


async def check():
    conn = await asyncpg.connect(**DB_CONFIG)

    # 检查新增菜单
    rows = await conn.fetch(
        """SELECT id, name, title, type, route_path, parent_id, tenant_id
           FROM sys_menu
           WHERE route_path LIKE '/admin/ai%' OR route_path LIKE '/admin/api%' OR route_path LIKE '/admin/cloud%'
           ORDER BY id"""
    )
    print(f"=== 新增菜单: {len(rows)} 条 ===")
    for r in rows[:8]:
        print(f"  id={r['id']} name={r['name']} | title={r['title']} | type={r['type']} | path={r['route_path']} | tenant={r['tenant_id'][:8] if r['tenant_id'] else 'NULL'}")

    # 检查是否有重复路由
    print("\n=== 检查重复（同tenant+同route_path的菜单数>1）===")
    dups = await conn.fetch(
        """SELECT route_path, tenant_id, count(*) as cnt
           FROM sys_menu
           WHERE route_path LIKE '/admin/ai%' OR route_path LIKE '/admin/api%' OR route_path LIKE '/admin/cloud%'
           GROUP BY route_path, tenant_id
           HAVING count(*) > 1"""
    )
    if dups:
        for d in dups:
            print(f"  ** 重复: path={d['route_path']} tenant={d['tenant_id'][:8] if d['tenant_id'] else 'NULL'} count={d['cnt']}")
    else:
        print("  (无重复)")

    # 统计租户分布
    print("\n=== 租户分布 ===")
    tenants = await conn.fetch(
        "SELECT tenant_id, count(*) FROM sys_menu WHERE route_path LIKE '/admin/ai%' OR route_path LIKE '/admin/api%' OR route_path LIKE '/admin/cloud%' GROUP BY tenant_id"
    )
    for t in tenants:
        print(f"  tenant={t['tenant_id'][:12] if t['tenant_id'] else 'NULL'}... 菜单数={t['count']}")

    await conn.close()


asyncio.run(check())
