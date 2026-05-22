"""
cloud_ai 配额限制服务 - 到期、次数、QPS、并发校验

校验顺序严格按规范第6节：
1. enabled → 2. start_time → 3. expire_time → 4. total_limit → 5. daily_limit → 6. monthly_limit

注意：QPS 和并发限制依赖 Redis，此处预留接口，基础实现仅做数据库层面校验。
"""

from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cloud_ai.models import AiTenantModelConfig, AiCallStatDaily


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


async def check_quota(db: AsyncSession, config: AiTenantModelConfig) -> QuotaCheckResult:
    """
    校验租户模型配置的访问限制
    校验顺序: enabled -> start_time -> expire_time -> total -> daily -> monthly
    """
    now = datetime.now()

    # 1. 配置是否启用
    if not config.enabled:
        return QuotaCheckResult.fail("AI_MODEL_DISABLED", "租户模型配置已停用")

    # 2. 开始时间校验
    if config.start_time and now < config.start_time:
        return QuotaCheckResult.fail("AI_ACCESS_NOT_STARTED", "租户访问时间未开始")

    # 3. 到期时间校验
    if config.expire_time and now > config.expire_time:
        return QuotaCheckResult.fail("AI_ACCESS_EXPIRED", "租户访问已到期")

    # 4. 总次数校验
    if config.total_limit is not None and (config.used_total or 0) >= config.total_limit:
        return QuotaCheckResult.fail("AI_QUOTA_EXCEEDED", "租户AI调用总次数已用完")

    # 5. 每日次数校验
    if config.daily_limit is not None:
        daily_count = await _get_daily_count(db, config.tenant_id, config.function_code, config.endpoint_id)
        if daily_count >= config.daily_limit:
            return QuotaCheckResult.fail("AI_QUOTA_EXCEEDED", "今日调用次数已用完")

    # 6. 每月次数校验
    if config.monthly_limit is not None:
        monthly_count = await _get_monthly_count(db, config.tenant_id, config.function_code, config.endpoint_id)
        if monthly_count >= config.monthly_limit:
            return QuotaCheckResult.fail("AI_QUOTA_EXCEEDED", "本月调用次数已用完")

    # QPS 和并发限制（预留 Redis 实现）
    # if config.qps_limit is not None: ...
    # if config.concurrent_limit is not None: ...

    return QuotaCheckResult.ok()


async def _get_daily_count(db: AsyncSession, tenant_id: str, function_code: str, endpoint_id: int | None) -> int:
    """查询某日调用次数（从统计表）"""
    today = date.today()
    stmt = select(func.coalesce(func.sum(AiCallStatDaily.total_count), 0)).where(
        AiCallStatDaily.stat_date == today,
        AiCallStatDaily.tenant_id == tenant_id,
        AiCallStatDaily.function_code == function_code,
    )
    if endpoint_id:
        stmt = stmt.where(AiCallStatDaily.endpoint_id == endpoint_id)
    result = await db.execute(stmt)
    return result.scalar() or 0


async def _get_monthly_count(db: AsyncSession, tenant_id: str, function_code: str, endpoint_id: int | None) -> int:
    """查询本月调用次数（从统计表）"""
    today = date.today()
    first_day = today.replace(day=1)
    stmt = select(func.coalesce(func.sum(AiCallStatDaily.total_count), 0)).where(
        AiCallStatDaily.stat_date >= first_day,
        AiCallStatDaily.stat_date <= today,
        AiCallStatDaily.tenant_id == tenant_id,
        AiCallStatDaily.function_code == function_code,
    )
    if endpoint_id:
        stmt = stmt.where(AiCallStatDaily.endpoint_id == endpoint_id)
    result = await db.execute(stmt)
    return result.scalar() or 0
