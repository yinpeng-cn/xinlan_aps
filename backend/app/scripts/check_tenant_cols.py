"""直接检查sys_tenant表结构 - 不使用ORM"""
import asyncio
import asyncpg


async def check():
    conn = await asyncpg.connect(
        user="admin",
        password="admin123",
        database="data_mart",
        host="192.168.1.188",
        port=5432,
    )
    rows = await conn.fetch(
        "SELECT column_name, data_type, is_nullable "
        "FROM information_schema.columns "
        "WHERE table_name = 'sys_tenant' "
        "ORDER BY ordinal_position"
    )
    print("=== sys_tenant 表当前列结构 ===")
    for r in rows:
        print(f"  {r['column_name']:25} {r['data_type']:15} nullable={r['is_nullable']}")
    print(f"\n共 {len(rows)} 列")

    await conn.close()


asyncio.run(check())
