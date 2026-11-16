"""
操作日志（sys_log）保留期清理调度任务

背景：框架只提供「人工选中 ids 删除」和「导出 CSV」，没有任何保留策略；
     sys_log 只记录写操作（GET 不入表），且无软删除列，所以过期行会一直堆。

口径：
  - 保留天数读 sys_param.xinlan_log_retention_days，<=0 表示不清理；
  - 总开关 sys_param.xinlan_log_cleanup_enabled；
  - sys_log.created_time 是无时区本地时间列，故用 datetime.now() 比较。
"""

from datetime import datetime, timedelta

from sqlalchemy import delete, func, select

from app.api.v1.module_system.log.model import OperationLogModel
from app.core.database import async_db_session
from app.core.logger import log
from app.utils.system_param_util import as_bool, as_int, get_param_value

RETENTION_DAYS_KEY = "xinlan_log_retention_days"
CLEANUP_ENABLED_KEY = "xinlan_log_cleanup_enabled"
DEFAULT_RETENTION_DAYS = 90


async def cleanup_expired_operation_logs() -> None:
    """
    删除超过保留期的操作日志。每天 04:10 由 APScheduler 触发。
    """
    async with async_db_session() as db:
        enabled = as_bool(await get_param_value(CLEANUP_ENABLED_KEY, db), default=True)
        if not enabled:
            log.info("🧹 操作日志自动清理开关为关闭，跳过本次执行")
            return

        days = as_int(await get_param_value(RETENTION_DAYS_KEY, db), default=DEFAULT_RETENTION_DAYS)
        if days <= 0:
            log.info("🧹 操作日志保留天数设置为 0（表示永久保留），跳过本次执行")
            return

        cutoff = datetime.now() - timedelta(days=days)
        expired_count = (
            await db.execute(
                select(func.count()).select_from(OperationLogModel).where(
                    OperationLogModel.created_time < cutoff
                )
            )
        ).scalar_one()

        if not expired_count:
            log.info(f"🧹 无超过 {days} 天的操作日志需要清理（截止 {cutoff:%Y-%m-%d %H:%M:%S}）")
            return

        result = await db.execute(delete(OperationLogModel).where(OperationLogModel.created_time < cutoff))
        await db.commit()
        log.info(
            f"🧹 操作日志清理完成：删除 {result.rowcount or 0} 条早于 "
            f"{cutoff:%Y-%m-%d %H:%M:%S}（保留 {days} 天）的记录"
        )
