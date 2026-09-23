from datetime import date
from decimal import Decimal

from sqlalchemy import text


# 把报工表里同一任务的 START、PROGRESS、COMPLETE 压缩为最后一次有效报工。
# 这样进度是“当前快照”，不会把累计报工重复相加。
_PROGRESS_SQL = text(
    """
    WITH latest_report AS (
        SELECT DISTINCT ON (r.tenant_id, r.task_id)
            r.tenant_id, r.task_id, r.batch_id, r.reported_at,
            r.good_qty, r.scrap_qty
        FROM public.xinlan_production_report r
        WHERE r.tenant_id = :tenant_id AND r.is_valid = TRUE
        ORDER BY r.tenant_id, r.task_id, r.reported_at DESC, r.id DESC
    )
    , batch_rollup AS (
        SELECT
            b.tenant_id, b.production_order_id,
            COALESCE(SUM(b.quantity), 0) AS batch_qty,
            COALESCE(SUM(material.shortage_qty), 0) AS material_shortage_qty,
            COALESCE(SUM(material.received_qty), 0) AS material_received_qty,
            COUNT(DISTINCT b.id) AS batch_count
        FROM public.xinlan_production_batch b
        LEFT JOIN (
            SELECT batch_id,
                SUM(GREATEST(shortage_qty - received_qty, 0)) AS shortage_qty,
                SUM(received_qty) AS received_qty
            FROM public.xinlan_purchase_requirement
            WHERE tenant_id = :tenant_id
            GROUP BY batch_id
        ) material ON material.batch_id = b.id
        WHERE b.tenant_id = :tenant_id
        GROUP BY b.tenant_id, b.production_order_id
    ), task_rollup AS (
        SELECT
            b.tenant_id, b.production_order_id,
            COALESCE(SUM(CASE WHEN lower(COALESCE(op.operation_code, '')) LIKE '%dye%'
                               OR COALESCE(op.operation_name, '') LIKE '%染%'
                              THEN COALESCE(lr.good_qty, 0) ELSE 0 END), 0) AS dye_qty,
            COALESCE(SUM(CASE WHEN lower(COALESCE(op.operation_code, '')) LIKE '%weav%'
                               OR COALESCE(op.operation_name, '') LIKE '%织%'
                              THEN COALESCE(lr.good_qty, 0) ELSE 0 END), 0) AS weave_qty,
            COALESCE(SUM(COALESCE(lr.good_qty, 0)), 0) AS completed_qty,
            MAX(COALESCE(lr.reported_at, t.updated_time, t.end_at)) AS updated_at,
            COUNT(DISTINCT t.id) AS task_count,
            COUNT(DISTINCT CASE WHEN t.status IN ('COMPLETED', 'DONE') THEN t.id END)
                AS completed_task_count
        FROM public.xinlan_production_batch b
        LEFT JOIN public.xinlan_schedule_task t
          ON t.tenant_id = b.tenant_id AND t.batch_id = b.id
        LEFT JOIN public.xinlan_process_operation pop
          ON pop.tenant_id = t.tenant_id AND pop.id = t.process_operation_id
        LEFT JOIN public.xinlan_operation op
          ON op.tenant_id = pop.tenant_id AND op.id = pop.operation_id
        LEFT JOIN latest_report lr
          ON lr.tenant_id = t.tenant_id AND lr.task_id = t.id
        WHERE b.tenant_id = :tenant_id
        GROUP BY b.tenant_id, b.production_order_id
    )
    SELECT
        so.id AS sales_order_id,
        so.sales_order_no AS order_no,
        so.promised_date AS due_date,
        sol.quantity AS line_qty,
        po.id AS production_order_id,
        po.production_order_no AS production_order_no,
        p.product_name AS product_name,
        c.customer_name AS customer_name,
        COALESCE(br.batch_qty, 0) AS batch_qty,
        COALESCE(br.material_shortage_qty, 0) AS material_shortage_qty,
        COALESCE(br.material_received_qty, 0) AS material_received_qty,
        COALESCE(tr.dye_qty, 0) AS dye_qty,
        COALESCE(tr.weave_qty, 0) AS weave_qty,
        COALESCE(tr.completed_qty, 0) AS completed_qty,
        tr.updated_at,
        COALESCE(br.batch_count, 0) AS batch_count,
        COALESCE(tr.task_count, 0) AS task_count,
        COALESCE(tr.completed_task_count, 0) AS completed_task_count
    FROM public.xinlan_sales_order so
    JOIN public.xinlan_sales_order_line sol
      ON sol.tenant_id = so.tenant_id
     AND sol.sales_order_id = so.id
     AND sol.status <> 'CANCELLED'
    LEFT JOIN public.xinlan_customer c
      ON c.tenant_id = so.tenant_id AND c.id = so.customer_id
    LEFT JOIN public.xinlan_product p
      ON p.tenant_id = sol.tenant_id AND p.id = sol.product_id
    LEFT JOIN public.xinlan_production_order po
      ON po.tenant_id = sol.tenant_id AND po.sales_order_line_id = sol.id
    LEFT JOIN batch_rollup br
      ON br.tenant_id = po.tenant_id AND br.production_order_id = po.id
    LEFT JOIN task_rollup tr
      ON tr.tenant_id = po.tenant_id AND tr.production_order_id = po.id
    WHERE so.tenant_id = :tenant_id
      AND (
          CAST(:sales_order_no AS VARCHAR) IS NULL
          OR so.sales_order_no ILIKE CAST(:sales_order_no AS VARCHAR)
      )
    ORDER BY so.promised_date, so.sales_order_no, po.production_order_no
    """
)


def _decimal(value: object) -> Decimal:
    """把数据库返回的 None/int/float 统一为 Decimal。"""

    return Decimal(str(value or 0))


def _percent(completed: Decimal, planned: Decimal) -> Decimal:
    if planned <= 0:
        return Decimal("0")
    return min(Decimal("100"), (completed / planned * 100).quantize(Decimal("0.1")))


def _line_metrics(row: dict) -> dict:
    """单条订单明细的绝对量；百分比由绝对量现算，不能跨行相加。"""

    planned = max(_decimal(row["batch_qty"]), _decimal(row["line_qty"]))
    return {
        "planned": planned,
        "completed": min(_decimal(row["completed_qty"]), planned),
        "dye_qty": _decimal(row["dye_qty"]),
        "weave_qty": _decimal(row["weave_qty"]),
        "shortage": _decimal(row["material_shortage_qty"]),
        "received": _decimal(row["material_received_qty"]),
    }


def _sum_metrics(rows: list[dict]) -> dict:
    totals = {key: Decimal("0") for key in _line_metrics(rows[0])}
    for row in rows:
        for key, value in _line_metrics(row).items():
            totals[key] += value
    return totals


def _join_unique(values: list[str]) -> str | None:
    return "、".join(dict.fromkeys(value for value in values if value)) or None


def _merge_by_order(rows: list[dict]) -> list[tuple[dict, list[dict]]]:
    """同一销售订单可能有多条明细行，按订单头合并为一条展示。

    数量口径：订单数量取各明细行计划量之和（单行计划量仍为该行的
    max(批次数, 明细数)，与行级口径一致），避免同一订单在列表里重复出现。
    """

    groups: dict[object, list[dict]] = {}
    for row in rows:
        groups.setdefault(row["sales_order_id"], []).append(row)

    merged_pairs = []
    for group in groups.values():
        head = dict(group[0])
        head["production_order_id"] = next(
            (row["production_order_id"] for row in group if row["production_order_id"]), None
        )
        head["production_order_no"] = _join_unique([row["production_order_no"] for row in group])
        head["product_name"] = _join_unique([row["product_name"] for row in group])
        for field in ("line_qty", "batch_qty", "batch_count", "task_count", "completed_task_count"):
            head[field] = sum((_decimal(row[field]) for row in group), Decimal("0"))
        updated = [row["updated_at"] for row in group if row["updated_at"]]
        head["updated_at"] = max(updated) if updated else None
        merged_pairs.append((head, group))
    return merged_pairs


def _status(row: dict, progress: Decimal, shortage: Decimal) -> tuple[str, str]:
    if not row["production_order_id"] or row["batch_count"] == 0:
        return "待排产", "待建立生产批次"
    if shortage > 0:
        return "备纱中", "存在未解决的物料缺口"
    if progress >= 100:
        return "待出货", "生产报工已达到订单数量"
    if row["completed_task_count"] or row["completed_qty"]:
        return "生产中", "已有生产报工，等待后续工序完成"
    return "排产中", "已有批次或任务，尚未收到生产报工"


def _risk(due: date, progress: Decimal, shortage: Decimal) -> tuple[str, str]:
    today = date.today()
    if progress < 100 and due < today:
        return "danger", "已超过承诺交期"
    if shortage > 0:
        return "warn", "物料缺口可能影响交期"
    if progress < 100 and (due - today).days <= 3:
        return "warn", "距离承诺交期不足 3 天"
    return "good", "当前暂无明显交期风险"


def _stage(name: str, completed: Decimal, planned: Decimal, status: str) -> dict:
    return {
        "stage": name,
        "progress": _percent(completed, planned),
        "status": status,
        "planned_qty": planned,
        "completed_qty": completed,
    }


def _to_output(row: dict, metrics: dict | None = None) -> dict:
    totals = metrics or _line_metrics(row)
    planned = totals["planned"]
    completed = totals["completed"]
    dye = _percent(totals["dye_qty"], planned)
    weave = _percent(totals["weave_qty"], planned)
    progress = _percent(completed, planned)
    shortage = totals["shortage"]
    received = totals["received"]
    status, stage_text = _status({**row, "completed_qty": completed}, progress, shortage)
    risk, risk_text = _risk(row["due_date"], progress, shortage)
    return {
        "sales_order_id": row["sales_order_id"],
        "order": row["order_no"],
        "production_order_id": row["production_order_id"],
        "mo": row["production_order_no"],
        "customer": row["customer_name"],
        "product": row["product_name"] or "未关联产品",
        "qty": planned,
        "due": row["due_date"],
        "material": "缺料" if shortage > 0 else "已齐套",
        "material_shortage_qty": shortage,
        "material_received_qty": received,
        "dye": dye,
        "weave": weave,
        # 当前数据库没有出货事实表，不能伪造出货量；接入 ERP/WMS 后再替换。
        "ship": Decimal("0"),
        "progress": progress,
        "status": status,
        "risk": risk,
        "risk_text": risk_text,
        "stage": stage_text,
        "source_note": "本地 PostgreSQL 聚合；ERP/MES/WMS 尚未接入",
        "stages": [
            _stage("采购", Decimal("0") if shortage > 0 else planned, planned, "缺料" if shortage > 0 else "完成"),
            _stage("印染", totals["dye_qty"], planned, "进行中" if dye < 100 else "完成"),
            _stage("织造", totals["weave_qty"], planned, "进行中" if weave < 100 else "完成"),
            _stage("出货", Decimal("0"), planned, "待外部系统"),
        ],
        "updated_at": row["updated_at"],
    }


class OrderProgressService:
    """订单进度只读聚合服务，不改变订单、批次或报工数据。"""

    @classmethod
    async def get_list_service(
        cls, session, tenant_id: str, sales_order_no: str | None = None
    ) -> list[dict]:
        result = await session.execute(
            _PROGRESS_SQL,
            {
                "tenant_id": tenant_id,
                "sales_order_no": f"%{sales_order_no}%" if sales_order_no else None,
            },
        )
        rows = [dict(row) for row in result.mappings().all()]
        return [
            _to_output(head, _sum_metrics(group)) for head, group in _merge_by_order(rows)
        ]
