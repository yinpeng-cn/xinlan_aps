"""检查并修复 sys_tenant 表结构"""
import asyncio

from sqlalchemy import text

from app.api.v1.module_system.tenant.model import TenantModel
from app.core.database import async_db_session, engine


async def check_table():
    """检查 sys_tenant 表结构"""
    print("=" * 50)
    print("检查 sys_tenant 表结构...")
    print("=" * 50)

    # 查询数据库中实际表结构
    async with async_db_session() as session:
        result = await session.execute(
            text(
                "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
                "WHERE table_name = 'sys_tenant' ORDER BY ordinal_position"
            )
        )
        print("\n=== 数据库实际表结构 ===")
        db_columns = {}
        for row in result:
            db_columns[row.column_name] = row.data_type
            nullable = "NULL" if row.is_nullable == "YES" else "NOT NULL"
            print(f"  {row.column_name} ({row.data_type}, {nullable})")

        print("\n=== 模型定义的列 ===")
        for c in TenantModel.__table__.columns:
            present = " 存在" if c.name in db_columns else " ❌ 缺失"
            print(f"  {c.name} ({c.type}){present}")

        # 查找缺失的列
        model_columns = {c.name: c for c in TenantModel.__table__.columns}
        missing_columns = [
            name for name in model_columns if name not in db_columns
        ]

        if missing_columns:
            print(f"\n{'=' * 50}")
            print(f"模型和数据库结构不匹配，删除旧表重建...")
            print(f"{'=' * 50}")
            await session.execute(text('DROP TABLE IF EXISTS sys_tenant CASCADE'))
            print("  ✅ 旧表已删除")
            await session.commit()
            print(f"\n✅ 表已删除，请重启服务以 recreate 表")
        else:
            print(f"\n✅ 表结构完整，无需修复。")


def _get_pg_type(col_type):
    """将 SQLAlchemy 类型转换为 PostgreSQL 类型字符串"""
    type_str = str(col_type)
    # 处理常见类型
    if "VARCHAR" in type_str:
        return type_str
    elif "INTEGER" in type_str:
        return "INTEGER"
    elif "BOOLEAN" in type_str:
        return "BOOLEAN"
    elif "TEXT" in type_str:
        return "TEXT"
    elif "DATETIME" in type_str or "TIMESTAMP" in type_str:
        return "TIMESTAMP"
    elif "FLOAT" in type_str:
        return "FLOAT"
    elif "NUMERIC" in type_str:
        return type_str
    else:
        return type_str


if __name__ == "__main__":
    asyncio.run(check_table())
