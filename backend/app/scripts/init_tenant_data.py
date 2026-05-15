"""检查并初始化默认租户数据"""
import asyncio
import asyncpg

DB_CONFIG = {
    "user": "admin",
    "password": "admin123",
    "database": "data_mart",
    "host": "192.168.1.188",
    "port": 5432,
}


async def check_and_init():
    conn = await asyncpg.connect(**DB_CONFIG)
    
    # 1. 检查 sys_tenant 表
    tenants = await conn.fetch("SELECT id, name, tenant_id FROM sys_tenant")
    print(f"=== sys_tenant {len(tenants)} 条记录 ===")
    for t in tenants:
        print(f"  id={t['id']}, name={t['name']}, tenant_id={t['tenant_id']}")
    
    # 2. 检查 sys_user 表
    users = await conn.fetch(
        "SELECT id, username, tenant_id FROM sys_user ORDER BY id"
    )
    print(f"\n=== sys_user {len(users)} 条记录 ===")
    for u in users:
        print(f"  id={u['id']}, username={u['username']}, tenant_id={u['tenant_id']}")
    
    # 3. 如果 sys_tenant 为空，创建默认租户
    if len(tenants) == 0:
        print("\n>>> sys_tenant 为空，创建默认租户...")
        await conn.execute(
            "INSERT INTO sys_tenant (name, code, \"order\", contact_name, contact_phone, email, address, "
            "uuid, status, description, created_time, updated_time, tenant_id) "
            "VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, NOW(), NOW(), $11)",
            "默认租户", "default", 1, "管理员", "13800138000", "admin@example.com",
            "默认地址", "default-tenant-uuid", "1", "系统默认租户", "1"
        )
        print("✅ 默认租户创建成功")
    else:
        print("\n>>> sys_tenant 已有数据，跳过创建")
    
    # 4. 检查是否有用户 tenant_id 为空
    null_tenant_users = await conn.fetch(
        "SELECT id, username FROM sys_user WHERE tenant_id IS NULL OR tenant_id = ''"
    )
    if null_tenant_users:
        print(f"\n>>> {len(null_tenant_users)} 个用户 tenant_id 为空，更新为默认租户...")
        for u in null_tenant_users:
            await conn.execute(
                "UPDATE sys_user SET tenant_id = '1' WHERE id = $1", u['id']
            )
            print(f"  ✅ 用户 {u['username']}(id={u['id']}) tenant_id -> '1'")
    
    # 5. admin用户特殊处理 - 确认admin的用户信息
    admin_user = await conn.fetchrow(
        "SELECT id, username, tenant_id FROM sys_user WHERE username = 'admin'"
    )
    if admin_user:
        print(f"\n=== admin 用户: id={admin_user['id']}, tenant_id='{admin_user['tenant_id']}' ===")
        if not admin_user['tenant_id'] or admin_user['tenant_id'] == '':
            await conn.execute(
                "UPDATE sys_user SET tenant_id = '1' WHERE id = $1", admin_user['id']
            )
            print("  ✅ admin tenant_id 已设置为 '1'")
    
    # 6. 最终验证
    print("\n=== 最终验证 ===")
    tenants = await conn.fetch("SELECT id, name, tenant_id FROM sys_tenant")
    for t in tenants:
        print(f"  租户: id={t['id']}, name={t['name']}, tenant_id={t['tenant_id']}")
    users = await conn.fetch(
        "SELECT id, username, tenant_id FROM sys_user ORDER BY id"
    )
    for u in users:
        print(f"  用户: id={u['id']}, username={u['username']}, tenant_id={u['tenant_id']}")
    
    await conn.close()


asyncio.run(check_and_init())
