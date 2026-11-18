"""Protect imported system tables whose PostgreSQL sequences may lag their data."""
from sqlalchemy import text

from app.core.exceptions import CustomException


async def next_system_id(session, table: str) -> int | None:
    if table not in {"sys_role", "sys_param"}:
        raise ValueError("Unsupported system table")
    if session.get_bind().dialect.name != "postgresql":
        return None
    # Also blocks writers that use the column default rather than this helper.
    await session.execute(text(f"LOCK TABLE public.{table} IN SHARE ROW EXCLUSIVE MODE"))
    duplicates = await session.scalar(text(
        f"SELECT EXISTS(SELECT 1 FROM public.{table} GROUP BY id HAVING count(*) > 1)"
    ))
    if duplicates:
        raise CustomException(msg="系统基础表存在重复ID，请先执行069系统设置数据完整性迁移", status_code=409)
    maximum = int(await session.scalar(text(f"SELECT COALESCE(max(id), 0) FROM public.{table}")))
    sequence = await session.scalar(text("SELECT pg_get_serial_sequence(:table, 'id')"), {"table": f"public.{table}"})
    if not sequence:
        return maximum + 1
    allocated = int(await session.scalar(text("SELECT nextval(CAST(:seq AS regclass))"), {"seq": sequence}))
    if allocated <= maximum:
        allocated = int(await session.scalar(text("SELECT setval(CAST(:seq AS regclass), :value, true)"), {"seq": sequence, "value": maximum + 1}))
    return allocated
