"""Weaving speed from ERP cards, using one pick per revolution."""

from decimal import Decimal, InvalidOperation

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


def weaving_rate_m_per_min(rpm, picks_per_inch, efficiency_percent) -> Decimal | None:
    try:
        rpm, picks_per_inch, efficiency_percent = (
            Decimal(str(value)) for value in (rpm, picks_per_inch, efficiency_percent)
        )
    except InvalidOperation:
        return None
    if not all(
        value.is_finite() and value > 0 for value in (rpm, picks_per_inch, efficiency_percent)
    ):
        return None
    return rpm * Decimal("0.0254") * efficiency_percent / (picks_per_inch * 100)


async def load_weaving_rates(
    session: AsyncSession, tenant_id: str, product_ids: set[int]
) -> dict[tuple[int, str], Decimal]:
    if not product_ids:
        return {}
    rows = await session.execute(text("""
        SELECT p.id AS product_id, upper(trim(k.zhijihao)) AS machine_code,
               k.chesu, k.weimi, coalesce(e.efficiency_percent, 100) AS efficiency_percent
        FROM public.xinlan_product p
        JOIN stg.stg_raw_x_zhizaozhizhougongyika k
          ON upper(trim(k.item)) = upper(trim(p.product_code))
        LEFT JOIN public.xinlan_weaving_card_efficiency e
          ON e.tenant_id = p.tenant_id AND e.source_card_id = k.id::text
        WHERE p.tenant_id = :tenant_id AND p.id = ANY(:product_ids)
          AND nullif(trim(k.zhijihao), '') IS NOT NULL
        ORDER BY p.id, upper(trim(k.zhijihao)), k.shangzhoushijian DESC NULLS LAST, k.id DESC
    """), {"tenant_id": tenant_id, "product_ids": list(product_ids)})
    rates = {}
    for row in rows.mappings().all():
        key = (row["product_id"], row["machine_code"])
        if key not in rates:
            rate = weaving_rate_m_per_min(row["chesu"], row["weimi"], row["efficiency_percent"])
            if rate is not None:
                rates[key] = rate
    return rates
