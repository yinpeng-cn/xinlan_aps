"""Read ERP dye speeds and tenant-scoped dye capacity settings."""

from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession


class DyeEfficiencyMigrationRequired(RuntimeError):
    pass


class DyeSpeedMigrationRequired(RuntimeError):
    pass


def _raise_if_migration_missing(exc: DBAPIError) -> None:
    original = getattr(exc, "orig", None)
    sqlstate = getattr(original, "sqlstate", None) or getattr(original, "pgcode", None)
    table_name = getattr(original, "table_name", None) or getattr(
        getattr(original, "diag", None), "table_name", None
    )
    if sqlstate == "42P01" and table_name == "xinlan_dye_capacity_efficiency":
        raise DyeEfficiencyMigrationRequired(
            "染色效率表尚未创建，请先执行 091_xinlan_dye_capacity_efficiency.sql"
        ) from exc


_LATEST_DYE_SPEEDS = """
WITH dye_source AS (
    SELECT '片染'::text AS dye_type,
           upper(trim(p.jitai)) AS machine,
           trim(p.chesu) AS speed,
           NULL::timestamp AS speed_at,
           p.planid::text AS source_id,
           p.etl_ts AS source_order_at,
           false AS has_actual_time_source
    FROM stg.stg_raw_x_craft_pianranplan p
    UNION ALL
    SELECT '束染'::text, upper(trim(p.jitai)), trim(p.srchesu),
           p.shuranshijian AS speed_at, p.planid::text, p.etl_ts, true
    FROM stg.stg_raw_x_craft_shuranplan p
), parsed AS (
    SELECT s.*, CASE WHEN speed ~ '^[0-9]+([.][0-9]+)?$'
                     THEN speed::numeric END AS speed_m_per_min
    FROM dye_source s
    WHERE NULLIF(machine, '') IS NOT NULL
), dye_ranked AS (
    SELECT s.*,
           row_number() OVER (machine_history ORDER BY speed_at DESC NULLS LAST,
               source_order_at DESC NULLS LAST, source_id DESC NULLS LAST) AS scope_rank,
           count(speed_at) OVER machine_history AS timed_count,
           min(speed_m_per_min) OVER machine_history AS min_speed,
           max(speed_m_per_min) OVER machine_history AS max_speed
    FROM parsed s
    WHERE speed_m_per_min > 0
    WINDOW machine_history AS (PARTITION BY dye_type, machine)
), latest_speeds AS (
    SELECT dye_type, machine, speed_at, source_id, has_actual_time_source,
           CASE WHEN timed_count > 0 OR min_speed = max_speed
                THEN speed_m_per_min END AS current_speed
    FROM dye_ranked
    WHERE scope_rank = 1
)
"""

_EFFECTIVE_DYE_SPEEDS = _LATEST_DYE_SPEEDS + """
, dye_machines AS (
    SELECT CASE
               WHEN w.workshop_code IN ('WS-DY-01', 'WS-DY-02')
                    OR w.workshop_name LIKE '%片染%' THEN '片染'
               WHEN w.workshop_code = 'WS-DY-03'
                    OR w.workshop_name LIKE '%束染%' THEN '束染'
           END AS dye_type,
           upper(trim(m.machine_code)) AS machine
    FROM public.xinlan_machine m
    JOIN public.xinlan_workshop w ON w.tenant_id = m.tenant_id AND w.id = m.workshop_id
    WHERE m.tenant_id = :tenant_id
      AND upper(trim(m.machine_type)) = 'DYEING'
      AND nullif(trim(m.machine_code), '') IS NOT NULL
), overrides AS (
    SELECT dye_type, machine_code AS machine, speed, updated_at
    FROM public.xinlan_dye_speed_override WHERE tenant_id = :tenant_id
), dye_keys AS (
    SELECT dye_type, machine FROM dye_machines WHERE dye_type IS NOT NULL
    UNION
    SELECT dye_type, machine FROM latest_speeds
    UNION
    SELECT dye_type, machine FROM overrides
), effective_speeds AS (
    SELECT k.dye_type, k.machine,
           s.has_actual_time_source,
           s.machine IS NOT NULL AS has_erp_speed,
           COALESCE(o.speed, s.current_speed) AS current_speed,
           COALESCE(date_trunc('second', o.updated_at AT TIME ZONE 'Asia/Shanghai'), s.speed_at)
               AS speed_at,
           CASE WHEN o.speed IS NULL THEN s.source_id END AS source_id,
           o.speed IS NOT NULL AS manual
    FROM dye_keys k
    LEFT JOIN latest_speeds s USING (dye_type, machine)
    LEFT JOIN overrides o USING (dye_type, machine)
)
"""

_LIST_SQL = text(_EFFECTIVE_DYE_SPEEDS + """
SELECT (SELECT COUNT(*) FROM effective_speeds) AS total,
       COALESCE(jsonb_agg(jsonb_build_object(
           'dye_type', s.dye_type,
           'machine', s.machine,
           'speed', s.current_speed,
           'speed_at', s.speed_at,
           'speed_time_status', CASE
               WHEN s.current_speed IS NULL AND NOT s.has_erp_speed THEN 'not_set'
               WHEN s.current_speed IS NULL THEN 'ambiguous'
               WHEN s.speed_at IS NOT NULL THEN 'available'
               WHEN s.has_actual_time_source THEN 'missing'
               ELSE 'column_unavailable'
           END,
           'theoretical_capacity', s.current_speed * 1440,
           'effective_capacity', s.current_speed * 1440 * COALESCE(w.efficiency_percent, 100) / 100,
           'capacity_status', CASE
               WHEN s.current_speed IS NOT NULL THEN 'available'
               WHEN s.has_erp_speed THEN 'missing_time'
               ELSE 'not_set'
           END,
           'capacity_unit', '米/日',
           'speed_unit', '米/分钟',
           'source_id', s.source_id,
           'source', CASE
               WHEN s.manual THEN '人工维护'
               WHEN NOT s.has_erp_speed THEN '设备台账'
               WHEN s.current_speed IS NULL THEN '车速有多条且不同，待补齐实际上机时间'
               WHEN s.dye_type = '束染' THEN '束染计划（stg_raw_x_craft_shuranplan）'
               WHEN s.has_actual_time_source THEN '片染计划（stg_raw_x_craft_pianranplan）'
               ELSE '片染计划（实际上机时间列未同步）'
           END
       ) ORDER BY s.dye_type, s.machine), '[]'::jsonb) AS items
FROM (
    SELECT * FROM effective_speeds ORDER BY dye_type, machine
    LIMIT :page_size OFFSET :offset
) s
LEFT JOIN LATERAL (
    SELECT m.workshop_id
    FROM public.xinlan_machine m
    WHERE m.tenant_id = :tenant_id AND upper(trim(m.machine_code)) = s.machine
    ORDER BY (m.machine_code = s.machine) DESC, m.id
    LIMIT 1
) m ON true
LEFT JOIN public.xinlan_workshop w ON w.tenant_id = :tenant_id AND w.id = m.workshop_id
""")

_RATE_SQL = text(_EFFECTIVE_DYE_SPEEDS + """
SELECT dye_type, machine, current_speed
FROM effective_speeds WHERE dye_type = ANY(:dye_types) AND current_speed > 0
""")

_UPSERT_SPEED_SQL = text(_EFFECTIVE_DYE_SPEEDS + """
INSERT INTO public.xinlan_dye_speed_override (tenant_id, dye_type, machine_code, speed)
SELECT :tenant_id, dye_type, machine, :speed
FROM effective_speeds
WHERE dye_type = :dye_type AND machine = :machine
ON CONFLICT (tenant_id, dye_type, machine_code) DO UPDATE
SET speed = EXCLUDED.speed, updated_at = now()
RETURNING dye_type, machine_code AS machine, speed
""")


def _with_piece_time(query):
    return text(
        str(query)
        .replace("NULL::timestamp AS speed_at", "p.shuranshijian AS speed_at", 1)
        .replace("false AS has_actual_time_source", "true AS has_actual_time_source", 1)
    )


_LIST_SQL_WITH_PIECE_TIME = _with_piece_time(_LIST_SQL)
_RATE_SQL_WITH_PIECE_TIME = _with_piece_time(_RATE_SQL)

_PIECE_TIME_COLUMN_SQL = text(
    """
SELECT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'stg'
      AND table_name = 'stg_raw_x_craft_pianranplan'
      AND column_name = 'shuranshijian'
)
"""
)

_UPSERT_EFFICIENCY_SQL = text(
    """
INSERT INTO public.xinlan_dye_capacity_efficiency
    (tenant_id, dye_type, product_code, machine_code, efficiency_percent, updated_at)
VALUES (:tenant_id, :dye_type, :product, :machine, :efficiency_percent, now())
ON CONFLICT (tenant_id, dye_type, product_code, machine_code) DO UPDATE
SET efficiency_percent = EXCLUDED.efficiency_percent,
    updated_at = now()
RETURNING dye_type, product_code, machine_code, efficiency_percent
"""
)


async def _execute_speed_query(session: AsyncSession, statement, params):
    try:
        return await session.execute(statement, params)
    except DBAPIError as exc:
        original = exc.orig
        sqlstate = getattr(original, "sqlstate", None) or getattr(original, "pgcode", None)
        if sqlstate == "42P01" and "xinlan_dye_speed_override" in str(original):
            raise DyeSpeedMigrationRequired(
                "染色车速表尚未创建，请先执行 008_xinlan_dye_speed.sql"
            ) from exc
        raise


async def list_dye_capacity(
    session: AsyncSession, tenant_id: str, page: int, page_size: int,
) -> dict:
    if page < 1 or not 1 <= page_size <= 200:
        raise ValueError("page must be positive and page_size must be between 1 and 200")
    has_piece_time = bool((await session.execute(_PIECE_TIME_COLUMN_SQL)).scalar_one())
    result = await _execute_speed_query(
        session,
        _LIST_SQL_WITH_PIECE_TIME if has_piece_time else _LIST_SQL,
        {"tenant_id": tenant_id, "page_size": page_size, "offset": (page - 1) * page_size},
    )
    row = result.mappings().one()
    total = row["total"]
    return {
        "items": row["items"],
        "total": total,
        "page": page,
        "page_size": page_size,
        "has_more": page * page_size < total,
    }


async def load_dye_rates(
    session: AsyncSession, tenant_id: str, dye_types: set[str],
) -> dict[str, dict[str, Decimal]]:
    """Read the same effective machine speeds displayed on the capacity page."""
    if not dye_types:
        return {}
    has_piece_time = "片染" in dye_types and bool(
        (await session.execute(_PIECE_TIME_COLUMN_SQL)).scalar_one()
    )
    result = await _execute_speed_query(
        session,
        _RATE_SQL_WITH_PIECE_TIME if has_piece_time else _RATE_SQL,
        {"tenant_id": tenant_id, "dye_types": sorted(dye_types)},
    )
    rates: dict[str, dict[str, Decimal]] = {}
    for row in result.mappings().all():
        rates.setdefault(row["dye_type"], {})[row["machine"]] = row["current_speed"]
    return rates


async def save_dye_speed(
    session: AsyncSession, tenant_id: str, dye_type: str, machine: str, speed: Decimal,
) -> dict | None:
    result = await _execute_speed_query(session, _UPSERT_SPEED_SQL, {
        "tenant_id": tenant_id, "dye_type": dye_type, "machine": machine.strip().upper(), "speed": speed,
    })
    row = result.mappings().one_or_none()
    if row is None:
        return None
    await session.commit()
    return dict(row)


async def save_dye_efficiency(
    session: AsyncSession,
    tenant_id: str,
    dye_type: str,
    product: str,
    machine: str,
    efficiency_percent: Decimal,
) -> dict:
    if dye_type not in {"片染", "束染"}:
        raise ValueError("dye_type must be 片染 or 束染")
    if not product.strip() or not machine.strip():
        raise ValueError("product and machine are required")
    if not Decimal("1") <= efficiency_percent <= Decimal("120"):
        raise ValueError("efficiency_percent must be between 1 and 120")
    try:
        result = await session.execute(
            _UPSERT_EFFICIENCY_SQL,
            {
                "tenant_id": tenant_id,
                "dye_type": dye_type,
                "product": product,
                "machine": machine,
                "efficiency_percent": efficiency_percent,
            },
        )
    except DBAPIError as exc:
        _raise_if_migration_missing(exc)
        raise
    row = result.mappings().one()
    await session.commit()
    return {
        "dye_type": row["dye_type"],
        "product": row["product_code"],
        "machine": row["machine_code"],
        "efficiency_percent": row["efficiency_percent"],
    }
