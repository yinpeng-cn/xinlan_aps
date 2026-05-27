"""
数据库迁移脚本：为 sys_notice_template 添加阿里云短信配置字段
运行方式: python -m app.scripts.migrate_sms_fields
"""
import asyncio
import os

os.environ['ENVIRONMENT'] = 'dev'

from sqlalchemy import text

from app.config.setting import settings
from app.core.database import create_async_pool


async def migrate():
    engine = await create_async_pool(url=settings.ASYNC_DB_URI)
    try:
        async with engine.begin() as conn:
            # 检查字段是否已存在
            result = await conn.execute(
                text("SELECT column_name FROM information_schema.columns WHERE table_name='sys_notice_template' AND column_name LIKE 'sms_%'")
            )
            existing = [row[0] for row in result.fetchall()]
            print(f"已存在的短信字段: {existing}")

            if 'sms_access_key_id' not in existing:
                await conn.execute(text("ALTER TABLE sys_notice_template ADD COLUMN sms_access_key_id VARCHAR(128)"))
                print("✅ 添加 sms_access_key_id")
            if 'sms_access_key_secret' not in existing:
                await conn.execute(text("ALTER TABLE sys_notice_template ADD COLUMN sms_access_key_secret VARCHAR(128)"))
                print("✅ 添加 sms_access_key_secret")
            if 'sms_sign_name' not in existing:
                await conn.execute(text("ALTER TABLE sys_notice_template ADD COLUMN sms_sign_name VARCHAR(64)"))
                print("✅ 添加 sms_sign_name")
            if 'sms_template_code' not in existing:
                await conn.execute(text("ALTER TABLE sys_notice_template ADD COLUMN sms_template_code VARCHAR(64)"))
                print("✅ 添加 sms_template_code")

            print("🎉 迁移完成")
    finally:
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(migrate())
