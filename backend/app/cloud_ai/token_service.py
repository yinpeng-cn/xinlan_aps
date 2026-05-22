"""
cloud_ai Token 服务 - 生成、哈希、校验

对外部调用方 Token 的管理：
1. 生成带 ai_ 前缀的随机 Token
2. SHA-256 哈希存储（不保存明文）
3. 查询时按哈希匹配，校验启用状态和到期时间
"""

import hashlib
import secrets
import string
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cloud_ai.models import AiCallerApp


def generate_raw_token() -> str:
    """生成明文 Token: ai_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx (32位随机)"""
    rand = "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(32))
    return f"ai_{rand}"


def hash_token(raw_token: str) -> str:
    """对 Token 做 SHA-256 哈希"""
    return hashlib.sha256(raw_token.encode()).hexdigest()


def get_token_prefix(raw_token: str) -> str:
    """取 Token 前缀用于展示: ai_xxxx..."""
    return raw_token[:12] + "..." if len(raw_token) > 15 else raw_token


async def validate_token(db: AsyncSession, raw_token: str) -> AiCallerApp | None:
    """校验 Token，返回 AiCallerApp 实例；失败返回 None"""
    token_hash = hash_token(raw_token)
    stmt = select(AiCallerApp).where(
        AiCallerApp.token_hash == token_hash,
        AiCallerApp.enabled == True,
        AiCallerApp.deleted == False,
    )
    result = await db.execute(stmt)
    app = result.scalars().first()
    if app is None:
        return None
    # 检查是否过期
    if app.expire_time and app.expire_time < datetime.now():
        return None
    return app
