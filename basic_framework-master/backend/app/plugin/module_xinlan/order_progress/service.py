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
            COALESCE(SUM(material.requirement_count), 0) AS material_requirement_count,
            COUNT(*) FILTER (WHERE upper(COALESCE(b.status, '')) IN ('MATERIAL_WAIT', 'MATERIAL_WAITING'))
                AS material_wait_batch_count,
            COUNT(DISTINCT b.id) AS batch_count
        FROM public.xinlan_production_batch b
        LEFT JOIN (
            SELECT batch_id,
                COUNT(*) AS requirement_count,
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
            COUNT(DISTINCT CASE WHEN upper(t.status) IN ('COMPLETED', 'DONE') THEN t.id END)
                AS completed_task_count,
            COUNT(DISTINCT CASE WHEN upper(t.status) IN ('RUNNING', 'IN_PROGRESS', 'STARTED') THEN t.id END)
                AS running_task_count,
            COUNT(DISTINCT CASE WHEN upper(t.status) = 'SCHEDULED' THEN t.id END)
                AS scheduled_task_count,
            COUNT(DISTINCT CASE WHEN upper(t.status) = 'PLANNED' THEN t.id END)
                AS planned_task_count,
            COUNT(DISTINCT lr.task_id) AS actual_report_count
        FROM public.xinlan_production_batch b
        LEFT JOIN public.xinlan_schedule_task t
          ON t.tenant_id = b.tenant_id AND t.batch_id = b.id
         AND upper(COALESCE(t.status, '')) <> 'CANCELLED'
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
        so.order_date,
        so.promised_date AS due_date,
        sol.id AS sales_order_line_id,
        sol.quantity AS line_qty,
        po.id AS production_order_id,
        po.production_order_no AS production_order_no,
        p.product_name AS product_name,
        c.customer_name AS customer_name,
        COALESCE(br.batch_qty, 0) AS batch_qty,
        COALESCE(br.material_shortage_qty, 0) AS material_shortage_qty,
        COALESCE(br.material_received_qty, 0) AS material_received_qty,
        COALESCE(br.material_requirement_count, 0) AS material_requirement_count,
        COALESCE(br.material_wait_batch_count, 0) AS material_wait_batch_count,
        COALESCE(tr.dye_qty, 0) AS dye_qty,
        COALESCE(tr.weave_qty, 0) AS weave_qty,
        COALESCE(tr.completed_qty, 0) AS completed_qty,
        tr.updated_at,
        COALESCE(br.batch_count, 0) AS batch_count,
        COALESCE(tr.task_count, 0) AS task_count,
        COALESCE(tr.completed_task_count, 0) AS completed_task_count,
        COALESCE(tr.running_task_count, 0) AS running_task_count,
        COALESCE(tr.scheduled_task_count, 0) AS scheduled_task_count,
        COALESCE(tr.planned_task_count, 0) AS planned_task_count,
        COALESCE(tr.actual_report_count, 0) AS actual_report_count,
        current_task.current_task_status,
        current_task.current_operation_name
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
    LEFT JOIN LATERAL (
        SELECT
            t.status AS current_task_status,
            COALESCE(op.operation_name, op.operation_code) AS current_operation_name
        FROM public.xinlan_production_batch b2
        JOIN public.xinlan_schedule_task t
          ON t.tenant_id = b2.tenant_id AND t.batch_id = b2.id
        LEFT JOIN public.xinlan_process_operation pop
          ON pop.tenant_id = t.tenant_id AND pop.id = t.process_operation_id
        LEFT JOIN public.xinlan_operation op
          ON op.tenant_id = pop.tenant_id AND op.id = pop.operation_id
        WHERE b2.tenant_id = po.tenant_id
          AND b2.production_order_id = po.id
          AND upper(COALESCE(t.status, '')) <> 'CANCELLED'
        ORDER BY
            CASE upper(t.status)
                WHEN 'RUNNING' THEN 1
                WHEN 'IN_PROGRESS' THEN 1
                WHEN 'STARTED' THEN 1
                WHEN 'SCHEDULED' THEN 2
                WHEN 'PLANNED' THEN 3
                WHEN 'DONE' THEN 5
                WHEN 'COMPLETED' THEN 5
                ELSE 4
            END,
            t.sequence_no, t.start_at, t.id
        LIMIT 1
    ) current_task ON TRUE
    WHERE so.tenant_id = :tenant_id
      AND (
          CAST(:sales_order_no AS VARCHAR) IS NULL
          OR so.sales_order_no ILIKE CAST(:sales_order_no AS VARCHAR)
      )
    -- 接单日期倒序：最新的订单排在最前；无接单日期的订单排在最后。
    ORDER BY so.order_date DESC NULLS LAST, so.sales_order_no, po.production_order_no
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
    """按销售订单明细行去重后汇总。

    同一明细行拆成多个生产订单时，SQL 会为每个生产订单重复返回该行的
    line_qty，直接逐行相加会把订单数量翻倍，所以计划量先在明细行内合并。
    """

    totals = {key: Decimal("0") for key in _line_metrics(rows[0])}
    batch_by_line: dict[object, Decimal] = {}
    line_qty_by_line: dict[object, Decimal] = {}
    for row in rows:
        line_key = row.get("sales_order_line_id") or row["sales_order_id"]
        for key, value in _line_metrics(row).items():
            if key != "planned":
                totals[key] += value
        batch_by_line[line_key] = batch_by_line.get(line_key, Decimal("0")) + _decimal(
            row["batch_qty"]
        )
        line_qty_by_line[line_key] = max(
            line_qty_by_line.get(line_key, Decimal("0")), _decimal(row["line_qty"])
        )
    totals["planned"] = sum(
        (max(batch_by_line[key], line_qty_by_line[key]) for key in batch_by_line),
        Decimal("0"),
    )
    totals["completed"] = min(totals["completed"], totals["planned"])
    return totals


def _join_unique(values: list[str]) -> str | None:
    return "、".join(dict.fromkeys(value for value in values if value)) or None


# 与 SQL 里 LATERAL 的排序口径一致：越靠前的任务越能代表订单当前所在环节。
_TASK_RANK = {"RUNNING": 0, "IN_PROGRESS": 0, "STARTED": 0, "SCHEDULED": 1, "PLANNED": 2}


def _pick_current_operation(group: list[dict]) -> str | None:
    """同一订单拆成多个生产订单时，取进度最靠前的那个生产订单的工序名。"""

    ranked = sorted(
        (row for row in group if row.get("current_operation_name")),
        key=lambda row: _TASK_RANK.get(str(row.get("current_task_status") or "").upper(), 3),
    )
    return ranked[0]["current_operation_name"] if ranked else None


def _merge_by_order(rows: list[dict]) -> list[tuple[dict, list[dict]]]:
    """同一销售订单可能有多条明细行，按订单头合并为一条展示。

    数量口径见 _sum_metrics：明细行计划量只计一次，再按订单相加。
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
        head["current_operation_name"] = _pick_current_operation(group)
        for field in (
            "line_qty",
            "batch_qty",
            "batch_count",
            "task_count",
            "completed_task_count",
            "running_task_count",
            "scheduled_task_count",
            "planned_task_count",
            "actual_report_count",
            "material_requirement_count",
            "material_wait_batch_count",
        ):
            head[field] = sum((_decimal(row.get(field)) for row in group), Decimal("0"))
        updated = [row["updated_at"] for row in group if row["updated_at"]]
        head["updated_at"] = max(updated) if updated else None
        merged_pairs.append((head, group))
    return merged_pairs


def _material_state(row: dict, shortage: Decimal) -> tuple[str, str]:
    """物料需求未同步时不能直接显示为“已齐套”。"""

    if shortage > 0:
        return "缺料", "存在未解决的物料缺口"
    if not row.get("production_order_id") or _decimal(row.get("batch_count")) <= 0:
        return "待排产", "尚未建立生产批次，暂无物料齐套结论"
    if _decimal(row.get("material_requirement_count")) <= 0:
        return "待核验", "尚未同步该批次物料需求，不能判定为已齐套"
    return "已齐套", "物料需求已同步且当前无缺口"


def _status(row: dict, progress: Decimal, shortage: Decimal) -> tuple[str, str]:
    """状态沿用页面「关键状态」标签词表，环节只写工序名。

    排产事实优先于物料等待：订单里只要有一个批次已排产，就说明排产已经发生，
    不能被另一个尚未齐套的批次盖成“备纱中”；缺口仍由齐套情况列和风险文案表达。
    """

    if not row["production_order_id"] or row["batch_count"] == 0:
        return "待排产", "待排产"
    if progress >= 100:
        return "待出货", "成品待出货"
    operation = row.get("current_operation_name")
    if row.get("running_task_count") or row.get("completed_task_count") or row.get("completed_qty"):
        return "生产中", operation or "生产中"
    if row.get("scheduled_task_count"):
        return "已排产", operation or "已排产"
    if row.get("planned_task_count") or row.get("task_count"):
        return "排程中", operation or "排程中"
    if row.get("material_wait_batch_count") or shortage > 0:
        return "备纱中", "备纱"
    return "已建批次", "待排程"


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
    material, material_text = _material_state(row, shortage)
    has_actual_report = _decimal(row.get("actual_report_count")) > 0 or completed > 0
    progress_text = f"{progress}%" if has_actual_report else "待报工"
    progress_state = "COMPLETED" if progress >= 100 else "REPORTED" if has_actual_report else "UNREPORTED"
    if not row["production_order_id"] or row["batch_count"] == 0:
        purchase_stage = "待建立批次"
    elif shortage > 0:
        purchase_stage = "缺料"
    elif _decimal(row.get("material_requirement_count")) <= 0:
        purchase_stage = "待核验"
    else:
        purchase_stage = "完成"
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
        "order_date": row.get("order_date"),
        "material": material,
        "material_state": material,
        "material_text": material_text,
        "material_shortage_qty": shortage,
        "material_received_qty": received,
        "dye": dye,
        "weave": weave,
        # 当前数据库没有出货事实表，不能伪造出货量；接入 ERP/WMS 后再替换。
        "ship": Decimal("0"),
        "progress": progress,
        "progress_text": progress_text,
        "progress_state": progress_state,
        "actual_report_count": int(_decimal(row.get("actual_report_count"))),
        "status": status,
        "risk": risk,
        "risk_text": risk_text,
        "stage": stage_text,
        "source_note": "计划状态来自 PostgreSQL；实际进度仅来自有效生产报工。当前无报工时不判定为 0% 已生产。",
        "stages": [
            _stage("采购", Decimal("0") if purchase_stage != "完成" else planned, planned, purchase_stage),
            _stage("印染", totals["dye_qty"], planned, "待报工" if not has_actual_report and dye == 0 else "进行中" if dye < 100 else "完成"),
            _stage("织造", totals["weave_qty"], planned, "待报工" if not has_actual_report and weave == 0 else "进行中" if weave < 100 else "完成"),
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
