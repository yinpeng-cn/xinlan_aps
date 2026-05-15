"""
删除 sys_tenant 表的 uuid 列，并更新默认租户的 tenant_id 为 uuid 格式。

由于 TenantModel 已改为继承 NoUuidModelMixin（不含 uuid 字段），
需要删除数据库中现有的 uuid 列以保持一致性。
同时为默认租户生成全局唯一的 tenant_id。
"""

import asyncio
import uuid

import asyncpg

DSN = "postgresql://admin:admin123@192.168.1.188:5432/data_mart"


async def drop_uuid_column():
    """删除 sys_tenant 表的 uuid 列并更新默认租户 tenant_id"""
    conn = await asyncpg.connect(DSN)
    try:
        # 检查 uuid 列是否存在
        row = await conn.fetchrow(
            """
            SELECT column_name FROM information_schema.columns
            WHERE table_name = 'sys_tenant' AND column_name = 'uuid'
            """
        )
        if row:
            print("🗑️  正在删除 sys_tenant 表的 uuid 列...")
            await conn.execute("ALTER TABLE sys_tenant DROP COLUMN uuid")
            print("✅ uuid 列已删除")
        else:
            print("ℹ️  uuid 列不存在，跳过删除")

        # 检查默认租户的 tenant_id
        row = await conn.fetchrow(
            "SELECT id, name, tenant_id FROM sys_tenant ORDER BY id LIMIT 1"
        )
        if row:
            name = row["name"]
            old_tenant_id = row["tenant_id"]
            print(f"📋 默认租户: {name}, 当前 tenant_id: {old_tenant_id}")
            # 如果默认租户的 tenant_id 不是 uuid 格式，更新为 uuid
            if len(old_tenant_id) < 20:
                new_tenant_id = uuid.uuid4().hex
                print(f"✅ 默认租户 tenant_id: {old_tenant_id} → {new_tenant_id}")
                await conn.execute(
                    "UPDATE sys_tenant SET tenant_id = $1 WHERE id = $2",
                    new_tenant_id,
                    row["id"],
                )

                # 同步更新 sys_user 表中关联的 tenant_id
                result = await conn.execute(
                    "UPDATE sys_user SET tenant_id = $1 WHERE tenant_id = $2",
                    new_tenant_id,
                    old_tenant_id,
                )
                print(f"✅ 已同步更新 sys_user 表: {result}")
            else:
                print("ℹ️  默认租户已经是 uuid 格式，无需更新")
        else:
            print("ℹ️  sys_tenant 表为空，跳过 tenant_id 更新")

        print("\n🎉 迁移完成！")
    except Exception as e:
        print(f"❌ 迁移失败: {e!s}")
        raise
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(drop_uuid_column())
