"""Read ERP dyeing capacity source rows and tenant-scoped efficiency settings."""

from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession


class DyeEfficiencyMigrationRequired(RuntimeError):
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


_DYE_SOURCE = """
WITH dye_source AS (
    SELECT '片染'::text AS dye_type,
           p.itemno::text AS product,
           p.jitai::text AS machine,
           p.chesu::text AS speed,
           NULL::timestamp AS speed_at,
           p.planid::text AS source_id,
           'stg_raw_x_craft_pianranplan'::text AS source,
           p.etl_ts AS source_order_at,
           false AS has_actual_time_source
    FROM stg.stg_raw_x_craft_pianranplan p
    WHERE NULLIF(trim(p.itemno), '') IS NOT NULL
      AND NULLIF(trim(p.jitai), '') IS NOT NULL
      AND NULLIF(trim(p.chesu), '') IS NOT NULL
      AND NULLIF(trim(p.planid), '') IS NOT NULL
    UNION ALL
    SELECT '束染'::text AS dye_type,
           p.itemno::text AS product,
           p.jitai::text AS machine,
           p.srchesu::text AS speed,
           p.shuranshijian AS speed_at,
           p.planid::text AS source_id,
           'stg_raw_x_craft_shuranplan'::text AS source,
           p.etl_ts AS source_order_at,
           true AS has_actual_time_source
    FROM stg.stg_raw_x_craft_shuranplan p
    WHERE NULLIF(trim(p.itemno), '') IS NOT NULL
      AND NULLIF(trim(p.jitai), '') IS NOT NULL
      AND NULLIF(trim(p.srchesu), '') IS NOT NULL
      AND NULLIF(trim(p.planid), '') IS NOT NULL
), valid_speeds AS (
    SELECT s.*, CASE WHEN trim(speed) ~ '^[0-9]+([.][0-9]+)?$'
                     THEN trim(speed)::numeric END AS speed_m_per_min
    FROM dye_source s
)
"""

_LIST_SQL = text(
    _DYE_SOURCE + """
, dye_ranked AS (
    SELECT s.*,
           row_number() OVER (
               PARTITION BY s.dye_type, s.product, s.machine
               ORDER BY s.speed_at DESC NULLS LAST,
                        s.source_order_at DESC NULLS LAST,
                        s.source_id DESC NULLS LAST
           ) AS scope_rank,
           count(s.speed_at) OVER (
               PARTITION BY s.dye_type, s.product, s.machine
           ) AS timed_count
    FROM valid_speeds s
    WHERE s.speed_m_per_min > 0
), eligible AS MATERIALIZED (
    SELECT * FROM dye_ranked WHERE timed_count = 0 OR scope_rank = 1
), selected AS MATERIALIZED (
    SELECT * FROM eligible
    ORDER BY dye_type, product, machine, speed_at DESC NULLS LAST,
             source_order_at DESC NULLS LAST, source_id DESC NULLS LAST
    LIMIT :page_size OFFSET :offset
)
SELECT (SELECT COUNT(*) FROM eligible) AS total,
       COALESCE(jsonb_agg(jsonb_build_object(
           'dye_type', s.dye_type,
           'product', s.product,
           'machine', s.machine,
           'speed', s.speed,
           'speed_at', s.speed_at,
           'speed_time_status', CASE
               WHEN s.has_actual_time_source AND s.speed_at IS NOT NULL THEN 'available'
               WHEN s.has_actual_time_source THEN 'missing'
               ELSE 'column_unavailable'
           END,
           'theoretical_capacity', s.speed_m_per_min * 1440,
           'effective_capacity', s.speed_m_per_min * 1440 * COALESCE(o.efficiency_percent, 100) / 100,
           'capacity_status', 'available',
           'capacity_unit', '米/日',
           'speed_unit', '米/分钟',
           'efficiency_percent', COALESCE(o.efficiency_percent, 100),
           'source_id', s.source_id,
           'source', CASE
               WHEN s.dye_type = '束染' THEN '束染计划（stg_raw_x_craft_shuranplan）'
               WHEN s.has_actual_time_source THEN '片染计划（stg_raw_x_craft_pianranplan）'
               ELSE '片染计划（实际上机时间列未同步）'
           END
       ) ORDER BY s.dye_type, s.product, s.machine, s.speed_at DESC NULLS LAST,
                  s.source_order_at DESC NULLS LAST, s.source_id DESC NULLS LAST),
       '[]'::jsonb) AS items
FROM selected s
LEFT JOIN public.xinlan_dye_capacity_efficiency o
  ON o.tenant_id = :tenant_id
 AND o.dye_type = s.dye_type
 AND o.product_code = s.product
 AND o.machine_code = s.machine
"""
)

_RATE_SQL = text(
    _DYE_SOURCE + """
SELECT p.id AS product_id, s.dye_type, upper(trim(s.machine)) AS machine_code,
       s.speed_at, s.speed_m_per_min, COALESCE(o.efficiency_percent, 100) AS efficiency_percent
FROM valid_speeds s
JOIN public.xinlan_product p
  ON p.tenant_id = :tenant_id AND upper(trim(p.product_code)) = upper(trim(s.product))
LEFT JOIN public.xinlan_dye_capacity_efficiency o
  ON o.tenant_id = p.tenant_id AND o.dye_type = s.dye_type
 AND o.product_code = s.product AND o.machine_code = s.machine
WHERE p.id = ANY(:product_ids) AND s.dye_type = ANY(:dye_types)
  AND s.speed_m_per_min > 0
ORDER BY s.speed_at DESC NULLS LAST, s.source_order_at DESC NULLS LAST, s.source_id DESC
"""
)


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


async def list_dye_capacity(session: AsyncSession, tenant_id: str, page: int, page_size: int) -> dict:
    if page < 1 or not 1 <= page_size <= 200:
        raise ValueError("page must be positive and page_size must be between 1 and 200")
    try:
        has_piece_time = bool((await session.execute(_PIECE_TIME_COLUMN_SQL)).scalar_one())
        result = await session.execute(
            _LIST_SQL_WITH_PIECE_TIME if has_piece_time else _LIST_SQL,
            {"tenant_id": tenant_id, "page_size": page_size, "offset": (page - 1) * page_size},
        )
    except DBAPIError as exc:
        _raise_if_migration_missing(exc)
        raise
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
    session: AsyncSession, tenant_id: str, product_ids: set[int], dye_types: set[str]
) -> dict[str, dict[tuple[int, str], Decimal]]:
    """Choose an effective m/min speed per dye type, ERP product and machine."""
    if not product_ids or not dye_types:
        return {}
    try:
        has_piece_time = "片染" in dye_types and bool(
            (await session.execute(_PIECE_TIME_COLUMN_SQL)).scalar_one()
        )
        result = await session.execute(
            _RATE_SQL_WITH_PIECE_TIME if has_piece_time else _RATE_SQL,
            {"tenant_id": tenant_id, "product_ids": sorted(product_ids), "dye_types": sorted(dye_types)},
        )
    except DBAPIError as exc:
        _raise_if_migration_missing(exc)
        raise

    rates: dict[str, dict[tuple[int, str], Decimal]] = {}
    untimed: dict[tuple[str, int, str], set[Decimal]] = {}
    for row in result.mappings().all():
        dye_type = row["dye_type"]
        key = (row["product_id"], row["machine_code"])
        rate = row["speed_m_per_min"] * row["efficiency_percent"] / 100
        if row["speed_at"] is not None:
            rates.setdefault(dye_type, {}).setdefault(key, rate)
        else:
            untimed.setdefault((dye_type, *key), set()).add(rate)
    # A missing timestamp does not affect the calculation if all usable speeds agree.
    for (dye_type, product_id, machine), candidates in untimed.items():
        if len(candidates) == 1:
            rates.setdefault(dye_type, {}).setdefault((product_id, machine), next(iter(candidates)))
    return rates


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
