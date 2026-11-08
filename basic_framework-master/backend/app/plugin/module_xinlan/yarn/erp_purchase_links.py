"""Read-only links to existing ERP staging snapshots; no Oracle calls or inventory writes."""
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from decimal import Decimal

from sqlalchemy import text

LOCAL_TZ = timezone(timedelta(hours=8))
TABLES = ("stg.stg_raw_srm_buy_yarnreq", "stg.stg_raw_srm_buy_yarnreqdtl",
          "stg.stg_raw_srm_wms_yarnin", "stg.stg_raw_srm_wms_yarnindtl",
          "stg.stg_clean_purchase_requirement", "stg.stg_clean_material")


def iso(value):
    if value is None:
        return None
    if isinstance(value, datetime) and value.tzinfo is None:
        value = value.replace(tzinfo=LOCAL_TZ)
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def unique(rows, field):
    return sorted({str(row[field]).strip() for row in rows if row.get(field) is not None and str(row[field]).strip()})


def summarize(details, receipts):
    """Do not choose one contract, supplier, or price from a many-valued source."""
    quantity = sum((Decimal(str(row.get("req_qty") or 0)) for row in details), Decimal(0))
    received = sum((Decimal(str(row.get("quantity") or 0)) for row in receipts), Decimal(0))
    prices = {Decimal(str(row["price"])) for row in details if row.get("price") is not None}
    price = next(iter(prices)) if len(prices) == 1 and all(row.get("price") is not None for row in details) else None
    dates = unique(details, "created_at")
    required = unique(details, "required_at")
    name = unique(details, "yarn_type")
    specs = unique(details, "spec")
    if not specs:
        specs = unique(details, "yarn_count")
    return {
        "isErpLinked": True, "receiptEvidenceMissing": not bool(receipts), "source": "ERP采购申请", "sourceDetails": details,
        "sourceRequestNumbers": unique(details, "request_no"),
        "contractNumbers": unique(details, "contract_no"),
        "documentDate": dates[0][:10] if len(dates) == 1 else None,
        "documentDateKind": "申请日期", "sourceCreatedAt": dates[0] if len(dates) == 1 else None,
        "requirementDate": required[0][:10] if len(required) == 1 else None,
        "qty": quantity, "quantityKind": "申请数量", "received": received,
        "sourceUnpurchasedQty": sum((Decimal(str(r.get("notbuy") or 0)) for r in details), Decimal(0)),
        "unitPrice": price, "priceKind": "含税单价", "amount": quantity * price if price is not None else None,
        "supplier": " / ".join(unique(details, "supplier")) or None,
        "name": " / ".join(name) or None, "spec": " / ".join(specs) or None,
        "status": "received" if quantity > 0 and received >= quantity else "partial" if received > 0 else "erp_requested",
        "receipts": receipts, "expectedDate": None, "latestDate": None,
        "sourceWarnings": (["当前快照未匹配到实际入库单，不能据此确认尚未到货"] if not receipts else []) + (["实际入库超过申请数量，请核对源单据"] if received > quantity else [])
            + (["源明细存在多个单价或部分单价缺失，合计行不展示统一单价"] if price is None else []),
    }


async def load_erp_purchase_links(session, tenant_id, plan_numbers):
    if not plan_numbers:
        return {}
    # Test/standalone installations may not have an ERP staging area at all.
    available = (await session.execute(text("SELECT to_regclass(name) IS NOT NULL FROM unnest(CAST(:names AS text[])) name"), {"names": list(TABLES)})).scalars().all()
    if not all(available):
        return {}
    rows = (await session.execute(text("""
        SELECT c.requirement_no, trim(h.code) request_no, h.id::text request_id,
               d.id::text detail_id, d.seq_no, upper(trim(d.yarnstyle)) material_code,
               nullif(trim(d.pono),'') contract_no, nullif(trim(d.gongyingshang),'') supplier,
               d.req_qty, d.notbuy, d.price, d.unit, h.create_time created_at, h.needdate required_at,
               h.bill_status request_status, h.in_status source_in_status,
               nullif(trim(d.wuliaotype),'') yarn_type, nullif(trim(d.shazhi),'') yarn_count,
               nullif(concat_ws(' · ',nullif(trim(d.shazhi),''),nullif(trim(d.yarncolor),'')),'') spec
        FROM stg.stg_clean_purchase_requirement c
        JOIN stg.stg_clean_material cm ON cm.tenant_id=c.tenant_id AND cm.id=c.material_id
        JOIN stg.stg_raw_srm_buy_yarnreqdtl d
          ON upper(trim(d.yarnstyle))=upper(trim(cm.material_code))
        JOIN stg.stg_raw_srm_buy_yarnreq h ON h.id::text=d.mid::text
          AND trim(h.code)||'-'||upper(trim(d.yarnstyle))=c.requirement_no
        WHERE c.tenant_id=:tenant AND c.requirement_no=ANY(CAST(:numbers AS text[]))
        ORDER BY c.requirement_no,h.id,d.seq_no,d.id
    """), {"tenant": tenant_id, "numbers": plan_numbers})).mappings().all()
    grouped = defaultdict(list)
    seen = set()
    for row in rows:
        identity = (row["requirement_no"], row["request_id"], row["detail_id"])
        if identity in seen:
            continue
        seen.add(identity)
        item = dict(row)
        item["created_at"], item["required_at"] = iso(item["created_at"]), iso(item["required_at"])
        grouped[item.pop("requirement_no")].append(item)
    # Aggregate receipt lines BEFORE joining to requests so several request details cannot multiply receipts.
    receipt_rows = (await session.execute(text("""
        WITH keys AS (
          SELECT DISTINCT trim(h.code) request_no, upper(trim(d.yarnstyle)) material_code,
                 c.requirement_no
          FROM stg.stg_clean_purchase_requirement c
          JOIN stg.stg_clean_material cm ON cm.tenant_id=c.tenant_id AND cm.id=c.material_id
          JOIN stg.stg_raw_srm_buy_yarnreqdtl d ON upper(trim(d.yarnstyle))=upper(trim(cm.material_code))
          JOIN stg.stg_raw_srm_buy_yarnreq h ON h.id::text=d.mid::text
            AND trim(h.code)||'-'||upper(trim(d.yarnstyle))=c.requirement_no
          WHERE c.tenant_id=:tenant AND c.requirement_no=ANY(CAST(:numbers AS text[]))
        )
        SELECT k.requirement_no,h.code receipt_no,h.in_time received_at,
               h.stock warehouse_code,d.place_name location_code,d.barcode lot_no,
               d.report_res quality_result, sum(coalesce(d.inqty,d.qty,0)) quantity
        FROM keys k
        JOIN stg.stg_raw_srm_wms_yarnin h ON trim(h.requist_no)=k.request_no
        JOIN stg.stg_raw_srm_wms_yarnindtl d ON d.mid::text=h.id::text
          AND upper(trim(d.yarnstyle))=k.material_code
        GROUP BY k.requirement_no,h.id,h.code,h.in_time,h.stock,d.place_name,d.barcode,d.report_res
        ORDER BY k.requirement_no,h.in_time,h.code,d.barcode
    """), {"tenant": tenant_id, "numbers": list(grouped)})).mappings().all() if grouped else []
    receipts = defaultdict(list)
    for row in receipt_rows:
        item = dict(row)
        key = item.pop("requirement_no")
        item["received_at"] = iso(item["received_at"])
        item["source"] = "ERP/WMS入库记录"
        receipts[key].append(item)
    return {key: summarize(details, receipts[key]) for key, details in grouped.items()}
