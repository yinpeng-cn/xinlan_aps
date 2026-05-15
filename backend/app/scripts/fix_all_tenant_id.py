"""
将所有表中 tenant_id='1' 的记录更新为默认租户的 UUID。

由于之前的迁移只更新了 sys_tenant 和 sys_user 表，
其他继承 TenantMixin 或 ModelMixin 的表（如 sys_role、sys_menu、sys_dept 等）
仍保留了旧 tenant_id='1'，导致租户隔离过滤（WHERE tenant_id=新UUID）查不到数据。
"""

import asyncio

import asyncpg

DSN = "postgresql://admin:admin123@192.168.1.188:5432/data_mart"


async def fix_all_tenant_id():
    conn = await asyncpg.connect(DSN)
    try:
        # 获取默认租户的 UUID
        row = await conn.fetchrow(
            "SELECT tenant_id FROM sys_tenant ORDER BY id LIMIT 1"
        )
        if not row:
            print("❌ sys_tenant 表为空，无法获取默认租户ID")
            return

        default_tenant_id = row["tenant_id"]
        print(f"✅ 默认租户 UUID: {default_tenant_id}")

        # 查询所有包含 tenant_id 列且列名为 'tenant_id' 的表
        tables = await conn.fetch(
            """
            SELECT table_name FROM information_schema.columns
            WHERE table_schema = 'public'
              AND column_name = 'tenant_id'
              AND table_name NOT IN ('sys_tenant')
            ORDER BY table_name
            """
        )

        updated_total = 0
        for table in tables:
            table_name = table["table_name"]
            result = await conn.execute(
                f"UPDATE {table_name} SET tenant_id = $1 WHERE tenant_id = '1'",
                default_tenant_id,
            )
            # asyncpg 返回 "UPDATE N" 格式
            count = int(result.split()[-1])
            if count > 0:
                print(f"  ✅ {table_name}: 更新 {count} 条记录")
                updated_total += count
            else:
                print(f"  ℹ️  {table_name}: 无需更新")

        print(f"\n🎉 迁移完成！共更新 {updated_total} 条记录")
    except Exception as e:
        print(f"❌ 迁移失败: {e!s}")
        raise
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(fix_all_tenant_id())
