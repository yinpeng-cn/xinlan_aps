"""更新所有旧tenant_id为默认租户"""
import asyncio
import asyncpg

DB_CONFIG = {
    "user": "admin",
    "password": "admin123",
    "database": "data_mart",
    "host": "192.168.1.188",
    "port": 5432,
}

# 获取所有旧tenant_id
OLD_TENANT_IDS = [
    '4b4ecfa1-1c11-4a7a-b7b5-fbdb8783fd73',
    'f6fa5d8e-f0b4-4fc7-bbe2-4bd38d22d172',
]


async def fix():
    conn = await asyncpg.connect(**DB_CONFIG)
    
    tables = await conn.fetch(
        "SELECT table_name FROM information_schema.columns "
        "WHERE column_name = 'tenant_id' AND table_schema = 'public' "
        "ORDER BY table_name"
    )
    
    for t in tables:
        table = t['table_name']
        if table == 'sys_tenant':
            # sys_tenant表自己不需要更新，因为已经有默认租户了
            continue
        for old_tid in OLD_TENANT_IDS:
            result = await conn.execute(
                f"UPDATE {table} SET tenant_id = '1' WHERE tenant_id = $1",
                old_tid
            )
            affected = result.split()[1] if ' ' in result else result
            if int(affected) > 0:
                print(f"✅ {table}: {affected} 条记录 tenant_id -> '1'")
    
    # 验证
    print("\n=== 验证: sys_user ===")
    users = await conn.fetch(
        "SELECT id, username, tenant_id FROM sys_user ORDER BY id"
    )
    for u in users:
        print(f"  用户: id={u['id']}, username={u['username']}, tenant_id={u['tenant_id']}")
    
    print("\n=== 验证: sys_tenant ===")
    tenants = await conn.fetch(
        "SELECT id, name, tenant_id FROM sys_tenant"
    )
    for t in tenants:
        print(f"  租户: id={t['id']}, name={t['name']}, tenant_id={t['tenant_id']}")
    
    await conn.close()


asyncio.run(fix())
