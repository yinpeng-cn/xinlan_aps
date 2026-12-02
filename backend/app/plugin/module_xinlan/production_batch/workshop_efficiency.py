"""Tenant-scoped workshop efficiencies used by capacity configuration and scheduling."""

from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


_WORKSHOP_TYPE = """
CASE
    WHEN upper(trim(w.workshop_type)) IN ('DYE', 'DYEING') THEN 'dye'
    WHEN upper(trim(w.workshop_type)) IN ('WEAVE', 'WEAVING') THEN 'weaving'
    WHEN upper(w.workshop_code) LIKE 'DYE%'
      OR upper(w.workshop_code) LIKE 'WS-DY%'
      OR w.workshop_name LIKE '%染%' THEN 'dye'
    WHEN upper(w.workshop_code) LIKE 'WEAVE%'
      OR upper(w.workshop_code) LIKE 'WS-WV%'
      OR w.workshop_name LIKE '%织%' THEN 'weaving'
END
"""

_LIST_SQL = text(f"""
    SELECT workshop_id, workshop_type, workshop_name, efficiency
    FROM (
        SELECT w.id::text AS workshop_id, {_WORKSHOP_TYPE} AS workshop_type,
               w.workshop_name, w.efficiency_percent AS efficiency
        FROM public.xinlan_workshop w
        WHERE w.tenant_id = :tenant_id
    ) workshops
    WHERE workshop_type IS NOT NULL
    ORDER BY workshop_type, workshop_name, workshop_id
""")

_UPDATE_SQL = text(f"""
    UPDATE public.xinlan_workshop w
    SET efficiency_percent = :efficiency
    WHERE w.tenant_id = :tenant_id AND w.id = :workshop_id
      AND ({_WORKSHOP_TYPE}) IS NOT NULL
    RETURNING w.id::text AS workshop_id, w.efficiency_percent AS efficiency
""")

_RATES_SQL = text("""
    SELECT id, efficiency_percent
    FROM public.xinlan_workshop
    WHERE tenant_id = :tenant_id AND efficiency_percent <> 100
""")


async def list_workshop_efficiencies(session: AsyncSession, tenant_id: str) -> list[dict]:
    rows = await session.execute(_LIST_SQL, {"tenant_id": tenant_id})
    return [dict(row) for row in rows.mappings().all()]


async def save_workshop_efficiency(
    session: AsyncSession, tenant_id: str, workshop_id: int, efficiency: Decimal,
) -> dict | None:
    result = await session.execute(_UPDATE_SQL, {
        "tenant_id": tenant_id, "workshop_id": workshop_id, "efficiency": efficiency,
    })
    row = result.mappings().one_or_none()
    if row is None:
        return None
    await session.commit()
    return dict(row)


async def load_workshop_efficiencies(session: AsyncSession, tenant_id: str) -> dict[int, Decimal]:
    rows = await session.execute(_RATES_SQL, {"tenant_id": tenant_id})
    return {workshop_id: efficiency for workshop_id, efficiency in rows.all()}
