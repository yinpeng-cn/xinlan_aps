"""Weaving speed from ERP cards, using one pick per revolution."""

import re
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


def normalize_workshop_name(value: str | None) -> str:
    """Normalize the APS workshop display name to ERP's zhizaodanwei value."""
    workshop = re.sub(r"\s+", "", str(value or "")).strip()
    if workshop.startswith("织造"):
        workshop = workshop[len("织造"):]
    return workshop.upper()


def normalize_beam_type(value: str | None) -> str:
    return re.sub(r"\s+", "", str(value or "")).strip().upper()


def allocate_beam_meters(
    quantity, beam_types: list[str], beam_capacities: list[Decimal], capacity_units: list[str | None] | None = None,
) -> list[tuple[str, Decimal]]:
    """Split actual order meters over selected beams in selection order.

    Every beam receives min(remaining meters, its actual meter capacity).
    Missing/non-meter capacity is an error because inventing an allocation
    would invent a duration.
    """
    try:
        remaining = Decimal(str(quantity))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("缺少有效订单米数，不能计算织造工时")
    if not remaining.is_finite() or remaining <= 0:
        raise ValueError("缺少有效订单米数，不能计算织造工时")
    if not beam_types:
        raise ValueError("缺少已匹配或已分配织轴，不能计算织造工时")
    normalized_types = [normalize_beam_type(kind) for kind in beam_types]
    if any(not kind for kind in normalized_types):
        raise ValueError("已分配织轴缺少轴型，不能计算织造工时")
    # With one effective speed for all axes, the entire order uses that rate;
    # physical capacities are relevant only when a speed change splits meters.
    if len(set(normalized_types)) == 1:
        return [(normalized_types[0], remaining)]
    if len(beam_capacities) != len(beam_types):
        raise ValueError("已分配织轴缺少实际容量，不能计算织造工时")
    units = capacity_units or [None] * len(beam_types)
    if len(units) != len(beam_types):
        raise ValueError("已分配织轴容量单位不完整，不能计算织造工时")
    allocations = []
    for beam_type, raw_capacity, unit in zip(normalized_types, beam_capacities, units):
        if remaining <= 0:
            break
        kind = beam_type
        if unit and str(unit).strip().upper() not in {"M", "METER", "METERS", "米"}:
            raise ValueError(f"织轴容量单位 {unit} 不是米，不能计算织造工时")
        try:
            capacity = Decimal(str(raw_capacity))
        except (InvalidOperation, TypeError, ValueError):
            raise ValueError("已分配织轴缺少有效米容量，不能计算织造工时")
        if not capacity.is_finite() or capacity <= 0:
            raise ValueError("已分配织轴缺少有效米容量，不能计算织造工时")
        meters = min(remaining, capacity)
        allocations.append((kind, meters))
        remaining -= meters
    if remaining > 0:
        raise ValueError("已分配织轴容量不足，不能计算织造工时")
    return allocations


def _positive_density(*values) -> Decimal | None:
    for value in values:
        try:
            density = Decimal(str(value).strip())
        except (InvalidOperation, ValueError, AttributeError):
            continue
        if density.is_finite() and density > 0:
            return density
    return None


def product_density_picks_per_inch(value) -> Decimal | None:
    """Parse a product-card density; bare values and cm units are roots/cm."""
    raw = str(value or "").strip()
    match = re.fullmatch(
        r"\s*(\d+(?:\.\d*)?|\.\d+)\s*((?:"
        r"(?:根|纬|picks?)\s*/\s*(?:厘米|cm|英寸|in(?:ch)?|10\s*(?:厘米|cm))|ppi))?\s*",
        raw, re.IGNORECASE,
    )
    if not match:
        return None
    try:
        density = Decimal(match.group(1))
    except InvalidOperation:
        return None
    if not density.is_finite() or density <= 0:
        return None
    unit = re.sub(r"\s+", "", match.group(2) or "").lower()
    if "ppi" in unit or any(token in unit for token in ("英寸", "/in", "每英寸", "inch", "in.")):
        return density
    if "10cm" in unit or "10厘米" in unit:
        density /= 10
    # Bare values and explicit cm units are stored in roots/cm.
    return density * Decimal("2.54")


async def load_weaving_rate_context(
    session: AsyncSession, tenant_id: str, batch_rows: list[dict]
) -> tuple[dict[tuple[str, str], Decimal], dict[int, Decimal], dict[int, str]]:
    """Load ERP/manual rpm by plant and beam type plus batch product-route data.

    Product scheduling-card density wins when valid. Product-specific ERP card
    density (matched by ``k.item``) is normalized to picks/inch. Explicit units are honored;
    unitless scheduling-card values use the schema's roots/cm convention. If the
    parameter is unusable, ERP WEIMI (picks/10cm) is the fallback. Beam type
    follows readiness: APS parameter, matched ERP card, then selected APS beam.
    """
    from app.plugin.module_xinlan.production_batch.weaving_speeds import load_weaving_speeds

    speed_rows = await load_weaving_speeds(session, tenant_id)
    speeds = {
        (normalize_workshop_name(workshop), normalize_beam_type(beam_type)): Decimal(speed)
        for (workshop, beam_type), speed in speed_rows.items()
        if normalize_workshop_name(workshop) and beam_type and speed is not None
    }
    batch_ids = sorted({int(row["id"]) for row in batch_rows if row.get("id") is not None})
    if not batch_ids:
        return speeds, {}, {}
    rows = await session.execute(text("""
        SELECT DISTINCT ON (pb.id)
               pb.id AS batch_id, line.product_id, pb.route_id,
               param.weft_density AS parameter_density,
               product_card.weimi AS card_density,
               COALESCE(NULLIF(trim(param.beam_type), ''),
                        NULLIF(trim(tech_beam.beam_type), ''),
                        NULLIF(trim(selected_beam.beam_type), '')) AS beam_type
        FROM public.xinlan_production_batch pb
        JOIN public.xinlan_production_order po
          ON po.tenant_id=pb.tenant_id AND po.id=pb.production_order_id
        JOIN public.xinlan_sales_order_line line
          ON line.tenant_id=po.tenant_id AND line.id=po.sales_order_line_id
        JOIN public.xinlan_sales_order so
          ON so.tenant_id=line.tenant_id AND so.id=line.sales_order_id
        JOIN public.xinlan_product product
          ON product.tenant_id=line.tenant_id AND product.id=line.product_id
        LEFT JOIN public.xinlan_product_scheduling_parameter param
          ON param.tenant_id=pb.tenant_id AND param.product_id=line.product_id
         AND param.route_id=pb.route_id AND param.status='ACTIVE'
        LEFT JOIN public.xinlan_beam selected_beam
          ON selected_beam.tenant_id=param.tenant_id AND selected_beam.id=param.beam_id
        LEFT JOIN LATERAL (
            SELECT oo.product_spec
            FROM public.xinlan_original_order oo
            WHERE oo.tenant_id=line.tenant_id AND oo.order_no=so.sales_order_no
              AND ((NULLIF(trim(line.source_detail_key), '') IS NOT NULL
                    AND oo.source_detail_key=line.source_detail_key)
                   OR (NULLIF(trim(line.source_detail_key), '') IS NULL
                       AND upper(trim(oo.order_product_no))=upper(trim(product.product_code))))
            ORDER BY oo.seq_no NULLS LAST, oo.id
            LIMIT 1
        ) order_card ON TRUE
        LEFT JOIN LATERAL (
            SELECT k.weimi
            FROM stg.stg_raw_x_zhizaozhizhougongyika k
            WHERE upper(trim(k.item))=upper(trim(product.product_code))
              AND NULLIF(trim(k.weimi::text), '') IS NOT NULL
            ORDER BY k.shangzhoushijian DESC NULLS LAST, k.id DESC
            LIMIT 1
        ) product_card ON TRUE
        LEFT JOIN LATERAL (
            SELECT NULLIF(trim(k.zhizhoulei), '') AS beam_type,
                   k.weimi
            FROM stg.stg_raw_x_zhizaozhizhougongyika k
            WHERE NULLIF(trim(order_card.product_spec), '') IS NOT NULL
              AND NULLIF(trim(k.guige), '') IS NOT NULL
              AND upper(trim(k.guige))=upper(trim(order_card.product_spec))
              AND NULLIF(trim(k.zhizhoulei), '') IS NOT NULL
            ORDER BY CASE WHEN upper(coalesce(k.status, '')) IN ('已上机','ACTIVE','有效') THEN 0 ELSE 1 END,
                     k.etl_ts DESC NULLS LAST, k.id DESC NULLS LAST
            LIMIT 1
        ) tech_beam ON TRUE
        WHERE pb.tenant_id=:tenant_id AND pb.id=ANY(:batch_ids)
        ORDER BY pb.id, param.effective_from DESC NULLS LAST, param.id DESC NULLS LAST
    """), {"tenant_id": tenant_id, "batch_ids": batch_ids})
    densities, beam_types = {}, {}
    for row in rows.mappings().all():
        key = int(row["batch_id"])
        density = product_density_picks_per_inch(row["parameter_density"])
        if density is None:
            card_density = _positive_density(row["card_density"])
            if card_density is not None:
                density = card_density / 10 * Decimal("2.54")
        if density is not None:
            densities[key] = density
        beam_type = normalize_beam_type(row["beam_type"])
        if beam_type:
            beam_types[key] = beam_type
    return speeds, densities, beam_types
