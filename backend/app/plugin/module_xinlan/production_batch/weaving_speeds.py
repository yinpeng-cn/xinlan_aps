"""Weaving-card speed modes and tenant-specific manual overrides."""

from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession


class WeavingSpeedMigrationRequired(RuntimeError):
    pass


# Exposed as one CTE for both the paginated configuration page and scheduling.
# Workshop name normalization beyond whitespace belongs to the caller.
WEAVING_SPEED_CTE = """
WITH source_values AS (
    SELECT trim(zhizaodanwei) AS workshop, trim(zhizhoulei) AS beam_type,
           trim(chesu::text) AS speed_text
    FROM stg.stg_raw_x_zhizaozhizhougongyika
    WHERE nullif(trim(zhizaodanwei), '') IS NOT NULL
      AND nullif(trim(zhizhoulei), '') IS NOT NULL
), valid_values AS (
    SELECT workshop, beam_type,
           CASE WHEN length(speed_text) <= 30
                     AND speed_text ~ '^([0-9]+([.][0-9]*)?|[.][0-9]+)$'
                THEN speed_text::numeric END AS speed
    FROM source_values
), ranked AS (
    SELECT workshop, beam_type, speed,
           row_number() OVER (PARTITION BY workshop, beam_type
                              ORDER BY count(*) DESC, speed ASC) AS rank
    FROM valid_values
    WHERE speed > 0
    GROUP BY workshop, beam_type, speed
), weaving_speeds AS (
    SELECT COALESCE(o.workshop, g.workshop) AS workshop,
           COALESCE(o.beam_type, g.beam_type) AS beam_type,
           COALESCE(o.speed, r.speed) AS speed
    FROM (SELECT DISTINCT workshop, beam_type FROM source_values) g
    LEFT JOIN ranked r ON r.workshop = g.workshop AND r.beam_type = g.beam_type AND r.rank = 1
    FULL JOIN (SELECT workshop, beam_type, speed
               FROM public.xinlan_weaving_speed_override WHERE tenant_id = :tenant_id) o
      ON o.workshop = g.workshop AND o.beam_type = g.beam_type
)
"""

_LIST_SQL = text(WEAVING_SPEED_CTE + r"""
, weaving_workshops AS (
    SELECT DISTINCT upper(regexp_replace(
        regexp_replace(w.workshop_name, '\s+', '', 'g'), '^织造', ''
    )) AS workshop
    FROM public.xinlan_workshop w
    WHERE w.tenant_id = :tenant_id
      AND (upper(trim(w.workshop_type)) IN ('WEAVE', 'WEAVING')
           OR upper(w.workshop_code) LIKE 'WS-WV%')
), beam_types AS (
    SELECT upper(regexp_replace(b.beam_type, '\s+', '', 'g')) AS beam_type
    FROM public.xinlan_beam b WHERE b.tenant_id = :tenant_id
    UNION
    SELECT upper(regexp_replace(beam_type, '\s+', '', 'g')) FROM weaving_speeds
), display_speeds AS (
    SELECT workshop, beam_type, speed FROM weaving_speeds
    UNION ALL
    SELECT w.workshop, b.beam_type, NULL::numeric AS speed
    FROM weaving_workshops w CROSS JOIN beam_types b
    WHERE w.workshop <> '' AND b.beam_type <> ''
      AND NOT EXISTS (
          SELECT 1 FROM weaving_speeds s
          WHERE upper(regexp_replace(
              regexp_replace(s.workshop, '\s+', '', 'g'), '^织造', ''
          )) = w.workshop
            AND upper(regexp_replace(s.beam_type, '\s+', '', 'g')) = b.beam_type
      )
), selected AS (
    SELECT workshop, beam_type, speed FROM display_speeds
    ORDER BY workshop, beam_type LIMIT :page_size OFFSET :offset
)
SELECT (SELECT count(*) FROM display_speeds) AS total,
       COALESCE(jsonb_agg(jsonb_build_object('workshop', workshop, 'beam_type', beam_type,
                                            'speed', speed)
                          ORDER BY workshop, beam_type), '[]'::jsonb) AS items
FROM selected
""")

_LOAD_SQL = text(WEAVING_SPEED_CTE + "SELECT workshop, beam_type, speed FROM weaving_speeds")
_UPSERT_SQL = text("""
INSERT INTO public.xinlan_weaving_speed_override (tenant_id, workshop, beam_type, speed)
VALUES (:tenant_id, :workshop, :beam_type, :speed)
ON CONFLICT (tenant_id, workshop, beam_type) DO UPDATE
SET speed = EXCLUDED.speed, updated_at = now()
RETURNING workshop, beam_type, speed
""")


async def _execute(session: AsyncSession, statement, params):
    try:
        return await session.execute(statement, params)
    except DBAPIError as exc:
        original = getattr(exc, "orig", None)
        sqlstate = getattr(original, "sqlstate", None) or getattr(original, "pgcode", None)
        if sqlstate == "42P01" and "xinlan_weaving_speed_override" in str(original):
            raise WeavingSpeedMigrationRequired(
                "织造车速覆盖表尚未创建，请先执行 007_xinlan_weaving_speed.sql"
            ) from exc
        raise


async def list_weaving_speeds(session: AsyncSession, tenant_id: str, page: int = 1,
                              page_size: int = 50) -> dict:
    if page < 1 or not 1 <= page_size <= 200:
        raise ValueError("invalid page or page_size")
    result = await _execute(session, _LIST_SQL, {
        "tenant_id": tenant_id, "page_size": page_size, "offset": (page - 1) * page_size,
    })
    row = result.mappings().one()
    return {"items": row["items"], "total": row["total"], "page": page,
            "page_size": page_size, "has_more": page * page_size < row["total"]}


async def load_weaving_speeds(session: AsyncSession, tenant_id: str) -> dict[tuple[str, str], Decimal]:
    result = await _execute(session, _LOAD_SQL, {"tenant_id": tenant_id})
    return {(row["workshop"], row["beam_type"]): row["speed"]
            for row in result.mappings().all() if row["speed"] is not None}


async def save_weaving_speed(session: AsyncSession, tenant_id: str, workshop: str,
                             beam_type: str, speed: Decimal) -> dict:
    workshop, beam_type = workshop.strip(), beam_type.strip()
    if not workshop or not beam_type or not speed.is_finite() or speed <= 0:
        raise ValueError("workshop, beam_type and positive finite speed are required")
    result = await _execute(session, _UPSERT_SQL, {
        "tenant_id": tenant_id, "workshop": workshop, "beam_type": beam_type, "speed": speed,
    })
    row = dict(result.mappings().one())
    await session.commit()
    return row
