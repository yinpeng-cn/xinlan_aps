"""
SMTP配置迁移脚本
将SMTP配置从sys_notice_template表移入sys_param表（全局配置）
"""
from __future__ import annotations

import asyncio
import os
from uuid import uuid4

os.environ["ENVIRONMENT"] = "dev"

from app.config.setting import get_settings
from sqlalchemy import create_engine, text


async def migrate() -> None:
    settings = get_settings()
    engine = create_engine(settings.DB_URI)

    async with engine.connect() as conn:
        # 1. 删除SMTP列
        for col in ("smtp_host", "smtp_port", "smtp_sender", "smtp_passcode", "smtp_ssl"):
            conn.execute(text(f"ALTER TABLE sys_notice_template DROP COLUMN IF EXISTS {col}"))
            print(f"✅ 删除 sys_notice_template.{col}")

        # 2. 插入sys_param全局配置
        default_config = {
            "smtp_host": "smtp.qq.com",
            "smtp_port": "465",
            "smtp_sender": "",
            "smtp_passcode": "",
            "smtp_ssl": "True",
        }
        for key, val in default_config.items():
            conn.execute(
                text(
                    "INSERT INTO sys_param (tenant_id, uuid, status, config_key, config_value, config_type, remark, created_time, updated_time) "
                    "VALUES (:tenant_id, :uuid, '0', :key, :val, 'Y', 'SMTP配置', now(), now()) "
                    "ON CONFLICT (config_key) DO UPDATE SET config_value = :val2"
                ),
                {"tenant_id": "1", "uuid": uuid4().hex, "key": key, "val": val, "val2": val},
            )
            print(f"✅ 插入 sys_param: {key} = {val}")

        await conn.commit()

    print("🎉 迁移完成")


if __name__ == "__main__":
    asyncio.run(migrate())
