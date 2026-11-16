"""
登录安全：连续失败计数与临时锁定

口径：
  - 计数与锁定标记都只存 Redis，TTL 到期自动解锁，不改 sys_user 表结构；
    因此 Redis 被清空时锁定状态会一并丢失（这是选择该实现的代价，换取零表变更）。
  - 参数全部来自 sys_param，改完即时生效，无需重启：
      xinlan_login_lock_enabled        是否启用（默认 true）
      xinlan_login_max_fail_attempts   触发锁定的连续失败次数（默认 5）
      xinlan_login_lock_minutes        锁定时长（分钟，默认 30）
  - 未启用 Redis（settings.REDIS_ENABLE=false）时本模块整体退化为不锁定。
"""

from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from app.core.exceptions import CustomException
from app.core.logger import log
from app.utils.system_param_util import as_bool, as_int, get_param_value

if TYPE_CHECKING:
    from redis.asyncio.client import Redis
    from sqlalchemy.ext.asyncio import AsyncSession

FAIL_KEY_PREFIX = "xinlan:login_fail"
LOCK_KEY_PREFIX = "xinlan:login_lock"

LOCK_ENABLED_KEY = "xinlan_login_lock_enabled"
MAX_FAIL_KEY = "xinlan_login_max_fail_attempts"
LOCK_MINUTES_KEY = "xinlan_login_lock_minutes"

DEFAULT_MAX_FAIL = 5
DEFAULT_LOCK_MINUTES = 30


async def _load_policy(redis: "Redis | None", db: "AsyncSession | None" = None) -> tuple[bool, int, int] | None:
    """读取锁定策略；Redis 不可用时返回 None 表示本模块不工作。"""
    if redis is None:
        return None

    # 复用请求已有的数据库会话，避免每次登录都新开连接
    enabled = as_bool(await get_param_value(LOCK_ENABLED_KEY, db), default=True)
    max_fail = as_int(await get_param_value(MAX_FAIL_KEY, db), default=DEFAULT_MAX_FAIL)
    lock_minutes = as_int(await get_param_value(LOCK_MINUTES_KEY, db), default=DEFAULT_LOCK_MINUTES)
    return enabled, max(1, max_fail), max(1, lock_minutes)


def _fail_key(username: str) -> str:
    return f"{FAIL_KEY_PREFIX}:{username}"


def _lock_key(username: str) -> str:
    return f"{LOCK_KEY_PREFIX}:{username}"


async def ensure_login_allowed(redis: "Redis | None", username: str, db: "AsyncSession | None" = None) -> None:
    """
    登录前检查：账号处于锁定期内则直接拒绝。

    异常:
    - CustomException: 账号被锁定时抛出，消息含剩余等待分钟数。
    """
    if redis is None or not username:
        return
    try:
        policy = await _load_policy(redis, db)
        if not policy or not policy[0]:
            return

        ttl = await redis.ttl(_lock_key(username))
        if ttl and ttl > 0:
            minutes = max(1, int(ttl // 60) + 1)
            raise CustomException(msg=f"账号已被临时锁定，请在 {minutes} 分钟后重试，或联系管理员解锁")
    except CustomException:
        raise
    except Exception as e:
        # 锁定判定依赖 Redis；Redis 异常时放行正常登录，不把系统故障扩大成无法登录
        log.warning(f"⚠️ 登录锁定检查异常，本次放行 {username}: {e!s}")


async def note_login_failure(
    redis: "Redis | None",
    username: str,
    db: "AsyncSession | None" = None,
) -> str:
    """
    记一次登录失败，返回可直接拼接到错误提示后的补充说明（无补充时为空串）。

    失败计数窗口与锁定时长一致：窗口内累计达到上限即写入锁定标记。
    """
    if redis is None or not username:
        return ""
    try:
        policy = await _load_policy(redis, db)
        if not policy:
            return ""

        enabled, max_fail, lock_minutes = policy
        fail_key = _fail_key(username)
        attempts = await redis.incr(fail_key)
        if int(attempts) == 1:
            await redis.expire(fail_key, lock_minutes * 60)

        if not enabled:
            return ""

        if int(attempts) < max_fail:
            return f"（连续失败 {attempts} 次，再失败 {max_fail - int(attempts)} 次将锁定 {lock_minutes} 分钟）"

        await redis.setex(_lock_key(username), lock_minutes * 60, datetime.now().isoformat(timespec="seconds"))
        await redis.delete(fail_key)
        log.warning(f"🔒 账号 {username} 连续登录失败 {attempts} 次，已锁定 {lock_minutes} 分钟")
        return f"（已连续失败 {max_fail} 次，账号锁定 {lock_minutes} 分钟）"
    except Exception as e:
        log.warning(f"⚠️ 记录登录失败次数异常，已忽略 {username}: {e!s}")
        return ""


async def clear_login_failures(redis: "Redis | None", username: str) -> None:
    """登录成功后清零失败计数与锁定标记。"""
    if redis is None or not username:
        return
    try:
        await redis.delete(_fail_key(username), _lock_key(username))
    except Exception as e:
        log.warning(f"⚠️ 清除登录失败计数异常，已忽略 {username}: {e!s}")


async def list_locked_accounts(redis: "Redis | None") -> list[dict]:
    """
    当前处于锁定期的账号列表（设置页展示用）。

    返回:
    - list[dict]: [{username, locked_at, remain_seconds, fail_attempts}]，按剩余时间倒序
    """
    if redis is None:
        return []

    accounts: list[dict] = []
    async for key in redis.scan_iter(match=f"{LOCK_KEY_PREFIX}:*", count=200):
        name = key[len(LOCK_KEY_PREFIX) + 1 :]
        ttl = await redis.ttl(key)
        if not ttl or ttl <= 0:
            continue
        accounts.append(
            {
                "username": name,
                "locked_at": await redis.get(key) or "",
                "remain_seconds": int(ttl),
                "fail_attempts": as_int(await redis.get(_fail_key(name)), default=0),
            }
        )

    accounts.sort(key=lambda item: item["remain_seconds"], reverse=True)
    return accounts


async def release_login_lock(redis: "Redis | None", username: str) -> int:
    """管理员手动解锁某个账号，返回删除的键数量。"""
    if redis is None or not username:
        return 0
    released = await redis.delete(_lock_key(username), _fail_key(username))
    if released:
        log.info(f"🔓 已手动解除账号 {username} 的登录锁定")
    return int(released or 0)


async def login_lock_policy(db: "AsyncSession | None" = None) -> dict:
    """当前生效的登录锁定策略（设置页展示用，参数缺省值也一并返回）。"""
    enabled = as_bool(await get_param_value(LOCK_ENABLED_KEY, db), default=True)
    max_fail = max(1, as_int(await get_param_value(MAX_FAIL_KEY, db), default=DEFAULT_MAX_FAIL))
    lock_minutes = max(1, as_int(await get_param_value(LOCK_MINUTES_KEY, db), default=DEFAULT_LOCK_MINUTES))
    return {
        "enabled": enabled,
        "max_fail_attempts": max_fail,
        "lock_minutes": lock_minutes,
        "unlock_after": (datetime.now() + timedelta(minutes=lock_minutes)).isoformat(sep=" ", timespec="seconds")
        if enabled
        else None,
    }
