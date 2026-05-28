"""
cloud_ai 配额限制服务 - 到期、次数、QPS、并发校验

校验顺序严格按规范第6节：
1. enabled → 2. total_limit → 3. daily_limit → 4. monthly_limit → 5. QPS → 6. 并发

注意：start_time 和 expire_time 已弃用（新增配置不再提供），QPS/并发依赖 Redis。
"""

import time
from datetime import date, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cloud_ai.models import AiTenantModelConfig, AiCallStatDaily
from app.core.redis_crud import RedisCURD
from app.core.logger import log


class QuotaCheckResult:
    """配额校验结果"""
    def __init__(self, passed: bool = True, error_code: str = "", error_msg: str = ""):
        self.passed = passed
        self.error_code = error_code
        self.error_msg = error_msg

    @classmethod
    def ok(cls):
        return cls()

    @classmethod
    def fail(cls, code: str, msg: str):
        return cls(passed=False, error_code=code, error_msg=msg)


async def check_quota(db: AsyncSession, config: AiTenantModelConfig, redis: Any = None) -> QuotaCheckResult:
    """
    校验租户模型配置的访问限制
    校验顺序: enabled -> total -> daily -> monthly -> QPS -> 并发
    日/月统计使用 Redis INCR 原子计数器（零 DB 查询）
    start_time / expire_time 已弃用，新增配置不再提供这两个字段
    """
    now = datetime.now()

    # 1. 配置是否启用
    if not config.enabled:
        return QuotaCheckResult.fail("AI_MODEL_DISABLED", "租户模型配置已停用")

    # [已弃用] 2. 开始时间校验
    # if config.start_time and now < config.start_time:
    #     return QuotaCheckResult.fail("AI_ACCESS_NOT_STARTED", "租户访问时间未开始")
    #
    # 3. 到期时间校验
    # if config.expire_time and now > config.expire_time:
    #     return QuotaCheckResult.fail("AI_ACCESS_EXPIRED", "租户访问已到期")

    # 2. 总次数校验（Redis INCR 原子计数器）
    if config.total_limit is not None:
        total_count = await _get_total_count(db, redis, config)
        log.info(f"配额校验: tenant={config.tenant_id} func={config.function_code} "
                 f"total_limit={config.total_limit} total_count={total_count}")
        if total_count >= config.total_limit:
            return QuotaCheckResult.fail("AI_QUOTA_EXCEEDED", "租户AI调用总次数已用完")
    else:
        log.debug(f"配额校验: tenant={config.tenant_id} func={config.function_code} total_limit=None(不限制)")

    # 5. 每日次数校验（Redis INCR 原子计数器）
    if config.daily_limit is not None:
        daily_count = await _get_daily_count(db, redis, config.tenant_id, config.function_code, config.endpoint_id)
        log.info(f"配额校验(日): tenant={config.tenant_id} func={config.function_code} "
                 f"daily_limit={config.daily_limit} daily_count={daily_count}")
        if daily_count >= config.daily_limit:
            return QuotaCheckResult.fail("AI_QUOTA_EXCEEDED", "今日调用次数已用完")

    # 6. 每月次数校验（Redis INCR 原子计数器）
    if config.monthly_limit is not None:
        monthly_count = await _get_monthly_count(db, redis, config.tenant_id, config.function_code, config.endpoint_id)
        log.info(f"配额校验(月): tenant={config.tenant_id} func={config.function_code} "
                 f"monthly_limit={config.monthly_limit} monthly_count={monthly_count}")
        if monthly_count >= config.monthly_limit:
            return QuotaCheckResult.fail("AI_QUOTA_EXCEEDED", "本月调用次数已用完")

    # 7. QPS限制（Redis 预递增校验，秒级滑动窗口）
    if config.qps_limit is not None and config.qps_limit > 0 and redis:
        _eid = config.endpoint_id or 0
        _second = int(time.time())
        _qps_key = f"ai:qps:{config.tenant_id}:{config.function_code}:{_eid}:{_second}"
        _qps_count = await RedisCURD(redis).incr(_qps_key)
        await RedisCURD(redis).expire(_qps_key, 2)
        if _qps_count > config.qps_limit:
            return QuotaCheckResult.fail("AI_QPS_EXCEEDED", "QPS超过限制")

    # 8. 并发限制（仅读检查，INCR/DECR 由 invoke 函数管理）
    if config.concurrent_limit is not None and config.concurrent_limit > 0 and redis:
        _eid = config.endpoint_id or 0
        _con_key = f"ai:concurrent:{config.tenant_id}:{config.function_code}:{_eid}"
        try:
            _con_val = await RedisCURD(redis).get(_con_key)
            if _con_val is not None and int(_con_val) >= config.concurrent_limit:
                return QuotaCheckResult.fail("AI_CONCURRENT_EXCEEDED", "并发调用数超过限制")
        except Exception as _:
            pass

    return QuotaCheckResult.ok()


async def _get_total_count(db: AsyncSession, redis: Any, config: AiTenantModelConfig) -> int:
    """查询总调用次数

    优先级: Redis INCR 原子计数器(0 DB) > DB SUM
    """
    eid = config.endpoint_id or 0
    counter_key = f"ai:counter:total:{config.tenant_id}:{config.function_code}:{eid}"
    if redis:
        try:
            val = await RedisCURD(redis).get(counter_key)
            if val is not None:
                return int(val)
        except Exception as e:
            log.warning(f"Redis总计数器读取失败: {e}")

    # 回退：DB SUM（不限定日期，全量统计）
    stmt = select(func.coalesce(func.sum(AiCallStatDaily.total_count), 0)).where(
        AiCallStatDaily.tenant_id == config.tenant_id,
        AiCallStatDaily.function_code == config.function_code,
    )
    if config.endpoint_id:
        stmt = stmt.where(AiCallStatDaily.endpoint_id == config.endpoint_id)
    result = await db.execute(stmt)
    # PostgreSQL SUM 返回 Decimal，必须转为 int 才能被 RedisCURD.set() 序列化
    raw = result.scalar()
    count = int(raw) if raw is not None else 0
    if redis:
        try:
            # 同步写入 INCR 计数器（Redis重启后接管 DB 历史值）
            await RedisCURD(redis).set(counter_key, count)
        except Exception as e:
            log.warning(f"Redis总计数器同步写入失败: {e}")
    return count


async def _get_daily_count(db: AsyncSession, redis: Any, tenant_id: str, function_code: str, endpoint_id: int | None) -> int:
    """查询某日调用次数

    优先级: Redis INCR 原子计数器(0 DB) > DB SUM
    endpoint_id 参与缓存键，确保多端点隔离
    """
    today = date.today()
    date_str = today.isoformat()
    eid = endpoint_id or 0

    # 1. Redis INCR 原子计数器（零 DB 查询）
    counter_key = f"ai:counter:daily:{tenant_id}:{function_code}:{eid}:{date_str}"
    if redis:
        try:
            val = await RedisCURD(redis).get(counter_key)
            if val is not None:
                return int(val)
        except Exception as e:
            log.warning(f"Redis INCR日计数器读取失败: {e}")

    # 2. 回退：DB SUM
    stmt = select(func.coalesce(func.sum(AiCallStatDaily.total_count), 0)).where(
        AiCallStatDaily.stat_date == today,
        AiCallStatDaily.tenant_id == tenant_id,
        AiCallStatDaily.function_code == function_code,
    )
    if endpoint_id:
        stmt = stmt.where(AiCallStatDaily.endpoint_id == endpoint_id)
    result = await db.execute(stmt)
    # PostgreSQL SUM 返回 Decimal，必须转为 int
    raw = result.scalar()
    count = int(raw) if raw is not None else 0
    if redis:
        try:
            # 同步写入 INCR 计数器，接管 DB 历史值
            await RedisCURD(redis).set(counter_key, count, 172800)
        except Exception as e:
            log.warning(f"Redis日计数器同步写入失败: {e}")
    return count


async def _get_monthly_count(db: AsyncSession, redis: Any, tenant_id: str, function_code: str, endpoint_id: int | None) -> int:
    """查询本月调用次数

    优先级: Redis INCR 原子计数器(0 DB) > DB SUM
    endpoint_id 参与缓存键，确保多端点隔离
    """
    today = date.today()
    first_day = today.replace(day=1)
    month_str = today.strftime('%Y-%m')
    eid = endpoint_id or 0

    # 1. Redis INCR 原子计数器（零 DB 查询）
    counter_key = f"ai:counter:monthly:{tenant_id}:{function_code}:{eid}:{month_str}"
    if redis:
        try:
            val = await RedisCURD(redis).get(counter_key)
            if val is not None:
                return int(val)
        except Exception as e:
            log.warning(f"Redis INCR月计数器读取失败: {e}")

    # 2. 回退：DB SUM
    stmt = select(func.coalesce(func.sum(AiCallStatDaily.total_count), 0)).where(
        AiCallStatDaily.stat_date >= first_day,
        AiCallStatDaily.stat_date <= today,
        AiCallStatDaily.tenant_id == tenant_id,
        AiCallStatDaily.function_code == function_code,
    )
    if endpoint_id:
        stmt = stmt.where(AiCallStatDaily.endpoint_id == endpoint_id)
    result = await db.execute(stmt)
    # PostgreSQL SUM 返回 Decimal，必须转为 int
    raw = result.scalar()
    count = int(raw) if raw is not None else 0
    if redis:
        try:
            # 同步写入 INCR 计数器，接管 DB 历史值
            await RedisCURD(redis).set(counter_key, count, 2764800)
        except Exception as e:
            log.warning(f"Redis月计数器同步写入失败: {e}")
    return count
