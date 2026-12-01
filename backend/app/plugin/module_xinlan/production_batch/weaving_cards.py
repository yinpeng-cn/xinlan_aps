"""Read-only ERP weaving cards with tenant-owned efficiency overrides."""

from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession


class WeavingCardMigrationRequired(RuntimeError):
    pass


def _raise_if_migration_missing(exc: DBAPIError) -> None:
    original = getattr(exc, "orig", None)
    sqlstate = getattr(original, "sqlstate", None) or getattr(original, "pgcode", None)
    table_name = getattr(original, "table_name", None) or getattr(
        getattr(original, "diag", None), "table_name", None
    )
    if sqlstate == "42P01" and table_name == "xinlan_weaving_card_efficiency":
        raise WeavingCardMigrationRequired(
            "织轴效率表尚未创建，请先执行 090_xinlan_weaving_card_efficiency.sql"
        ) from exc


_LIST_SQL = text(
    """
WITH selected AS (
    SELECT row_number() OVER (ORDER BY k.id) AS ordinal,
           k.id::text AS id,
           k.zhizhouhao::text AS zhizhouhao,
           k.zhijihao::text AS zhijihao,
           k.item::text AS item,
           k.chesu::text AS chesu
    FROM stg.stg_raw_x_zhizaozhizhougongyika k
    ORDER BY k.id
    LIMIT :page_size OFFSET :offset
)
SELECT (SELECT COUNT(*) FROM stg.stg_raw_x_zhizaozhizhougongyika) AS total,
       COALESCE(jsonb_agg(jsonb_build_object(
           'id', s.id,
           'zhizhouhao', s.zhizhouhao,
           'zhijihao', s.zhijihao,
           'item', s.item,
           'chesu', s.chesu,
           'efficiency_percent', COALESCE(o.efficiency_percent, 100)
       ) ORDER BY s.ordinal), '[]'::jsonb) AS items
FROM selected s
LEFT JOIN public.xinlan_weaving_card_efficiency o
  ON o.tenant_id = :tenant_id AND o.source_card_id = s.id
"""
)

_UPSERT_EFFICIENCY_SQL = text(
    """
INSERT INTO public.xinlan_weaving_card_efficiency
    (tenant_id, source_card_id, efficiency_percent, updated_at)
SELECT :tenant_id, :source_card_id, :efficiency_percent, now()
WHERE EXISTS (
    SELECT 1 FROM stg.stg_raw_x_zhizaozhizhougongyika WHERE id::text = :source_card_id
)
ON CONFLICT (tenant_id, source_card_id) DO UPDATE
SET efficiency_percent = EXCLUDED.efficiency_percent,
    updated_at = now()
RETURNING source_card_id, efficiency_percent
"""
)


async def list_weaving_cards(
    session: AsyncSession, tenant_id: str, page: int = 1, page_size: int = 50
) -> dict:
    if page < 1 or not 1 <= page_size <= 200:
        raise ValueError("page must be positive and page_size must be between 1 and 200")
    try:
        result = await session.execute(
            _LIST_SQL,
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


async def save_weaving_card_efficiency(
    session: AsyncSession,
    tenant_id: str,
    source_card_id: str,
    efficiency_percent: Decimal,
) -> dict | None:
    if not Decimal("1") <= efficiency_percent <= Decimal("120"):
        raise ValueError("efficiency_percent must be between 1 and 120")
    try:
        result = await session.execute(
            _UPSERT_EFFICIENCY_SQL,
            {
                "tenant_id": tenant_id,
                "source_card_id": source_card_id,
                "efficiency_percent": efficiency_percent,
            },
        )
    except DBAPIError as exc:
        _raise_if_migration_missing(exc)
        raise
    row = result.mappings().one_or_none()
    if row is None:
        return None
    await session.commit()
    return {"id": row["source_card_id"], "efficiency_percent": row["efficiency_percent"]}
