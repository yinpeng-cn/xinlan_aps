"""Auditable batch-history means and the user-authorized ledger mean fallback."""
import asyncio
from collections import defaultdict
import re
import unicodedata
from decimal import Decimal, ROUND_CEILING
from fractions import Fraction
from sqlalchemy import text

RULE_VERSION = "V3.3.50_CATEGORY_YARN_BATCH_MEAN_V2"
LEDGER_COMPAT_RULE = "LEDGER_ARITHMETIC_MEAN_COMPAT_V1"


def summarize_ledger_mean(rows, beam_type=None, beam_spec=None, *, include_values=True):
    """User-authorized legacy fallback; ledger lengths are not batch history.

    Preserve the old sample range and hierarchy, replacing only the median.
    Exact rational mean prevents rounding up one extra beam at integer edges.
    """
    valid=[]
    for row in rows:
        try:
            value=Decimal(str(row.get('capacity')))
        except Exception:
            continue
        if value.is_finite() and 1<=value<6000:
            valid.append(row)
    typ,spec=str(beam_type or '').strip(),str(beam_spec or '').strip()
    groups=[]
    if typ and spec:
        groups.append(('TYPE_SPEC','同轴类同规格', [r for r in valid if str(r.get('beam_type') or '').strip()==typ and str(r.get('specification') or '').strip()==spec]))
    if typ:
        groups.append(('TYPE','同轴类',[r for r in valid if str(r.get('beam_type') or '').strip()==typ]))
    groups.append(('TENANT','本租户台账',valid))
    for level,label,selected in groups:
        if not selected:
            continue
        mean=sum((Fraction(Decimal(str(r['capacity']))) for r in selected),Fraction(0))/len(selected)
        result = dict(meters=float(mean),meters_decimal=str(Decimal(mean.numerator)/Decimal(mean.denominator)),
                    meters_numerator=mean.numerator,meters_denominator=mean.denominator,
                    sample_count=len(selected),sample_ids=[r['id'] for r in selected],
                    level=level,level_label=label+'台账算术均值兼容',rule_version=LEDGER_COMPAT_RULE,
                    basis_source='LEDGER_COMPATIBILITY',compatibility_fallback=True,
                    source='public.xinlan_beam.capacity <- Oracle X_ZHIZAOZHIZHOUGUANLI.LENGTH',
                    sample_rule='1 <= capacity < 6000 meters; legacy range',
                    warning='缺少有效匹配染色批次历史，采用台账长度算术均值兼容计算；不属于协议历史样本。')
        if include_values:
            result['sample_values'] = [dict(id=r['id'],capacity=str(r['capacity'])) for r in selected]
        return result
    return dict(meters=None,meters_decimal=None,sample_count=0,reason='NO_LEDGER_SAMPLES')


def ledger_baseline_groups(rows):
    """Group once instead of rescanning the full ledger for every type/spec.

    The read API keeps sample IDs and exact means; full sample values remain
    available to formal calculation/auditing through summarize_ledger_mean.
    """
    types, specs = defaultdict(list), defaultdict(list)
    for row in rows:
        typ, spec = str(row.get('beam_type') or '').strip(), str(row.get('specification') or '').strip()
        if typ:
            types[typ].append(row)
            if spec:
                specs[(typ, spec)].append(row)
    return dict(
        plant=summarize_ledger_mean(rows, include_values=False),
        types=[dict(beam_type=typ, **summarize_ledger_mean(group, typ, include_values=False))
               for typ, group in sorted(types.items())],
        specs=[dict(beam_type=typ, specification=spec,
                    **summarize_ledger_mean(group, typ, spec, include_values=False))
               for (typ, spec), group in sorted(specs.items())],
    )


async def ledger_mean_fallback(session, tenant_id, beam_type=None, beam_spec=None):
    rows=(await session.execute(text('''SELECT id,beam_type,specification,capacity
        FROM public.xinlan_beam WHERE tenant_id=:tenant AND capacity>=1 AND capacity<6000
        ORDER BY id'''),{'tenant':tenant_id})).mappings().all()
    return await asyncio.to_thread(summarize_ledger_mean, rows, beam_type, beam_spec)

def normalize_yarn_spec(value):
    # Keep material composition and separators: do not equate distinct yarns.
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(value or ""))).upper()

def normalize_product(value):
    return unicodedata.normalize("NFKC", str(value or "")).strip().upper()

def summarize_history(rows, product_category, yarn_spec):
    product, yarn = normalize_product(product_category), normalize_yarn_spec(yarn_spec)
    result = dict(meters=None, meters_decimal=None, level=None, level_label="无匹配历史",
                  sample_count=0, sample_ids=[], sample_revisions=[], rule_version=RULE_VERSION,
                  product_category=product, yarn_spec=yarn, p10=None, p90=None)
    if not product or not yarn:
        return dict(result, reason="NO_MATCH_KEY")
    selected = []
    seen = set()
    for row in rows:
        if normalize_product(row.get("product_category")) != product or normalize_yarn_spec(row.get("yarn_spec")) != yarn:
            continue
        if not row.get("is_valid", True):
            continue
        meters, qty = Decimal(str(row["dye_meters"])), Decimal(str(row["empty_beam_qty"]))
        if not meters.is_finite() or not qty.is_finite() or meters <= 0 or qty <= 0 or qty != qty.to_integral_value():
            continue
        key = row.get("batch_no") or (row.get("source_system"), row.get("source_record_id"))
        if key in seen and (row.get("batch_no") or row.get("source_record_id")):
            raise ValueError("重复有效历史批次，需先修复来源记录")
        seen.add(key)
        selected.append((row["id"], Fraction(meters) / Fraction(qty)))
    if not selected:
        return dict(result, reason="NO_HISTORY")
    exact = sum((v for _, v in selected), Fraction(0)) / len(selected)
    mean = Decimal(exact.numerator) / Decimal(exact.denominator)
    selected_ids = {i for i, _ in selected}
    return dict(result, meters=float(mean), meters_decimal=str(mean),
                meters_numerator=exact.numerator, meters_denominator=exact.denominator, level="CATEGORY_YARN",
                level_label="同产品分类同原纱逐批算术均值", sample_count=len(selected),
                sample_ids=[i for i, _ in selected],
                sample_revisions=[{"id":r["id"],"revision":r.get("revision",1),"source_system":r.get("source_system"),"source_record_id":r.get("source_record_id")} for r in rows if r["id"] in selected_ids], reason=None)

def beam_demand_quantity(meters, baseline):
    if not baseline.get("meters_decimal"):
        return None
    value = Decimal(str(meters))
    if not value.is_finite() or value <= 0:
        raise ValueError("本次染色米数必须大于0")
    if baseline.get("meters_numerator") and baseline.get("meters_denominator"):
        demand = Fraction(value) / Fraction(baseline["meters_numerator"], baseline["meters_denominator"])
        return (demand.numerator + demand.denominator - 1) // demand.denominator
    return int((value / Decimal(baseline["meters_decimal"])).to_integral_value(rounding=ROUND_CEILING))

def grouped_history_statistics(rows, product_code=None, yarn_spec=None, *, product_category=None):
    """Pure calculation: group once, preserving sample order and exact means."""
    grouped = defaultdict(list)
    requested = None
    if product_category is not None or product_code is not None or yarn_spec is not None:
        requested = (normalize_product(product_category), normalize_yarn_spec(yarn_spec))
    for row in rows:
        key = (normalize_product(row["product_category"]), normalize_yarn_spec(row["yarn_spec"]))
        if requested is None or key == requested:
            grouped[key].append(row)
    keys = sorted(grouped) if requested is None else [requested]
    return dict(source="public.xinlan_beam_usage_history", rule_version=RULE_VERSION,
                plant={"meters": None, "sample_count": 0}, types=[], specs=[],
                groups=[summarize_history(grouped[key], *key) for key in keys])


async def history_statistics(session, tenant_id, product_code=None, yarn_spec=None, *, product_category=None):
    # No session cache: an import within the same transaction must immediately invalidate samples.
    rows = (await session.execute(text("""
        SELECT id, product_code, product_category, yarn_spec, dye_meters, empty_beam_qty,
               is_valid, source_system, source_record_id, batch_no, revision
        FROM public.xinlan_beam_usage_history
        WHERE tenant_id=:tenant AND is_valid=true ORDER BY id
    """), {"tenant": tenant_id})).mappings().all()
    # Only materialized rows cross the thread boundary; AsyncSession stays here.
    return await asyncio.to_thread(grouped_history_statistics, rows, product_code, yarn_spec,
                                   product_category=product_category)

async def import_history(session, tenant_id, rows, operator_id=None):
    # Tenant advisory lock serializes source corrections and duplicate batch detection.
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": "beam-history:"+tenant_id})
    ids = []
    for data in rows:
        r = data.model_dump()
        r.update(tenant_id=tenant_id, operator_id=operator_id)
        r["product_code"] = normalize_product(r.get("product_code"))
        r["product_category"] = normalize_product(r["product_category"])
        r["yarn_spec"] = normalize_yarn_spec(r["yarn_spec"])
        existing = (await session.execute(text("""SELECT id, revision, product_code, product_category, yarn_spec,
             dye_meters, empty_beam_qty, batch_no, is_valid FROM public.xinlan_beam_usage_history
             WHERE tenant_id=:tenant_id AND source_system=:source_system AND source_record_id=:source_record_id
             FOR UPDATE"""), r)).mappings().first()
        if existing:
            same = all(existing[k] == r[k] for k in ("product_code", "product_category", "yarn_spec", "dye_meters", "empty_beam_qty", "batch_no", "is_valid"))
            if r["revision"] < existing["revision"] or (r["revision"] == existing["revision"] and not same):
                raise ValueError("历史修订号过期或同一修订内容冲突")
            if r["revision"] == existing["revision"]:
                ids.append(existing["id"])
                continue
        if r["is_valid"]:
            duplicate = await session.scalar(text("""SELECT id FROM public.xinlan_beam_usage_history
                WHERE tenant_id=:tenant_id AND product_category=:product_category AND yarn_spec=:yarn_spec
                  AND batch_no=:batch_no AND is_valid AND
                  (source_system IS DISTINCT FROM :source_system OR source_record_id IS DISTINCT FROM :source_record_id)
                LIMIT 1"""), r)
            if duplicate:
                raise ValueError("同产品分类同原纱的历史批次已经存在，禁止重复累计")
        row = (await session.execute(text("""
          INSERT INTO public.xinlan_beam_usage_history
          (tenant_id, product_code, product_category, product_name, yarn_spec, dye_meters, empty_beam_qty,
           source_system, source_record_id, batch_no, is_valid, revision, import_batch_id, created_id, updated_id)
          VALUES (:tenant_id,:product_code,:product_category,:product_name,:yarn_spec,:dye_meters,:empty_beam_qty,
           :source_system,:source_record_id,:batch_no,:is_valid,:revision,:import_batch_id,:operator_id,:operator_id)
          ON CONFLICT (tenant_id,source_system,source_record_id) WHERE source_record_id IS NOT NULL
          DO UPDATE SET product_code=excluded.product_code, product_category=excluded.product_category, product_name=excluded.product_name,
            yarn_spec=excluded.yarn_spec,dye_meters=excluded.dye_meters,empty_beam_qty=excluded.empty_beam_qty,
            batch_no=excluded.batch_no,is_valid=excluded.is_valid,revision=excluded.revision,
            import_batch_id=excluded.import_batch_id,updated_time=now(),updated_id=excluded.updated_id
          RETURNING id
        """), r)).scalar_one()
        ids.append(row)
    return {"ids": ids, "processed": len(ids), "rule_version": RULE_VERSION}
