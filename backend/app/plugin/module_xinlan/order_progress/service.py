from datetime import date, datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import text

from app.core.read_cache import READ_CACHE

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
    , route_dye AS (
        SELECT pop.tenant_id, pop.route_id,
            string_agg(DISTINCT op.operation_name, '、' ORDER BY op.operation_name) AS dye_process
        FROM public.xinlan_process_operation pop
        JOIN public.xinlan_operation op ON op.tenant_id = pop.tenant_id AND op.id = pop.operation_id
        WHERE pop.tenant_id = :tenant_id AND op.operation_name IN ('片染', '束染')
        GROUP BY pop.tenant_id, pop.route_id
    ), batch_rollup AS (
        SELECT
            b.tenant_id, b.production_order_id,
            COALESCE(SUM(b.quantity), 0) AS batch_qty,
            COALESCE(SUM(material.shortage_qty), 0) AS material_shortage_qty,
            COALESCE(SUM(material.received_qty), 0) AS material_received_qty,
            COALESCE(SUM(material.requirement_count), 0) AS material_requirement_count,
            COUNT(DISTINCT b.id) AS batch_count,
            jsonb_agg(jsonb_build_object('batch_id', b.id, 'batch_no', b.batch_no,
                'quantity', b.quantity, 'dye_process', rd.dye_process) ORDER BY b.batch_no) AS all_batches
        FROM public.xinlan_production_batch b
        LEFT JOIN route_dye rd ON rd.tenant_id = b.tenant_id AND rd.route_id = b.route_id
        LEFT JOIN (
            SELECT batch_id,
                COUNT(*) AS requirement_count,
                SUM(GREATEST(shortage_qty - received_qty, 0)) AS shortage_qty,
                SUM(received_qty) AS received_qty
            FROM public.xinlan_purchase_requirement
            WHERE tenant_id = :tenant_id
            GROUP BY batch_id
        ) material ON material.batch_id = b.id
        WHERE b.tenant_id = :tenant_id AND upper(COALESCE(b.status, '')) NOT IN ('CANCELLED', 'CANCELED')
        GROUP BY b.tenant_id, b.production_order_id
    ), task_members AS (
        -- 合缸任务关联多个批次；主批次和关联表取并集，避免漏计或重复。
        SELECT t.id AS task_id, t.batch_id FROM public.xinlan_schedule_task t
        WHERE t.tenant_id = :tenant_id AND t.batch_id IS NOT NULL
        UNION
        SELECT tb.task_id, tb.batch_id FROM public.xinlan_schedule_task_batch tb
        JOIN public.xinlan_schedule_task t ON t.id = tb.task_id
        JOIN public.xinlan_production_batch b ON b.id = tb.batch_id AND b.tenant_id = t.tenant_id
        WHERE t.tenant_id = :tenant_id
    ), member_quantity AS (
        SELECT tm.task_id, SUM(b.quantity) AS quantity
        FROM task_members tm JOIN public.xinlan_production_batch b ON b.id = tm.batch_id
        GROUP BY tm.task_id
    ), task_facts AS (
        SELECT DISTINCT ON (b.id, t.process_operation_id)
            b.tenant_id, b.production_order_id, b.id AS batch_id, b.batch_no, b.quantity,
            t.id AS task_id, t.status, t.sequence_no, t.start_at, t.end_at,
            sp.status AS plan_status,
            COALESCE(op.operation_name, op.operation_code) AS operation_name,
            CASE WHEN lower(COALESCE(op.operation_code, '')) LIKE '%weav%'
                       OR COALESCE(op.operation_name, '') LIKE '%织%' THEN 'weave'
                 WHEN lower(COALESCE(op.operation_code, '')) LIKE '%dye%'
                       OR COALESCE(op.operation_name, '') LIKE '%染%' THEN 'dye'
                 ELSE 'other' END AS kind,
            LEAST(b.quantity, GREATEST(0, COALESCE(lr.good_qty, 0))
                * b.quantity / NULLIF(mq.quantity, 0)) AS good_qty,
            lr.task_id AS report_task_id,
            COALESCE(lr.reported_at, t.updated_time) AS updated_at
        FROM task_members tm
        JOIN public.xinlan_production_batch b ON b.id = tm.batch_id
        JOIN public.xinlan_schedule_task t ON t.id = tm.task_id
        JOIN member_quantity mq ON mq.task_id = t.id
        LEFT JOIN public.xinlan_schedule_plan sp ON sp.id = t.plan_id AND sp.tenant_id = t.tenant_id
        LEFT JOIN public.xinlan_process_operation pop
          ON pop.tenant_id = t.tenant_id AND pop.id = t.process_operation_id
        LEFT JOIN public.xinlan_operation op ON op.tenant_id = pop.tenant_id AND op.id = pop.operation_id
        LEFT JOIN latest_report lr ON lr.tenant_id = t.tenant_id AND lr.task_id = t.id
        WHERE b.tenant_id = :tenant_id
          AND upper(COALESCE(t.status, '')) NOT IN ('CANCELLED', 'CANCELED')
          AND upper(COALESCE(b.status, '')) NOT IN ('CANCELLED', 'CANCELED')
          AND upper(COALESCE(sp.status, '')) NOT IN ('CANCELLED', 'CANCELED')
        ORDER BY b.id, t.process_operation_id,
                 (lr.task_id IS NOT NULL OR upper(COALESCE(t.status, '')) IN
                  ('RUNNING', 'IN_PROGRESS', 'STARTED', 'COMPLETED', 'DONE')) DESC,
                 (COALESCE(sp.status, '') = 'CONFIRMED') DESC, t.plan_id DESC, t.id DESC
    ), batch_progress AS (
        SELECT tenant_id, production_order_id, batch_id, batch_no, quantity,
            -- 同批不同工序的累计量不能相加。织造实际启动代表该批印染已交接。
            LEAST(quantity, GREATEST(
                COALESCE(MAX(good_qty) FILTER (WHERE kind = 'dye'), 0),
                CASE WHEN BOOL_OR(kind = 'weave' AND (good_qty > 0 OR
                    upper(status) IN ('RUNNING', 'IN_PROGRESS', 'STARTED', 'COMPLETED', 'DONE')))
                    THEN quantity ELSE 0 END)) AS dye_qty,
            LEAST(quantity, COALESCE(MAX(good_qty) FILTER (WHERE kind = 'weave'), 0)) AS weave_qty,
            COALESCE(array_agg(task_id) FILTER (WHERE kind = 'dye'), ARRAY[]::bigint[]) AS dye_task_ids,
            jsonb_agg(jsonb_build_object('task_id', task_id, 'kind', kind,
                'status', status, 'plan_status', plan_status, 'operation_name', operation_name, 'start_at', start_at,
                'end_at', end_at, 'good_qty', good_qty, 'has_report', report_task_id IS NOT NULL)) AS tasks
        FROM task_facts
        GROUP BY tenant_id, production_order_id, batch_id, batch_no, quantity
    ), task_rollup AS (
        SELECT bp.tenant_id, bp.production_order_id,
            SUM(bp.dye_qty) AS dye_qty, SUM(bp.weave_qty) AS weave_qty,
            SUM(bp.weave_qty) AS completed_qty,
            jsonb_agg(jsonb_build_object('batch_id', bp.batch_id, 'batch_no', bp.batch_no,
                'quantity', bp.quantity, 'dye_qty', bp.dye_qty, 'weave_qty', bp.weave_qty,
                'dye_task_ids', bp.dye_task_ids, 'tasks', bp.tasks) ORDER BY bp.batch_no) AS batches,
            MAX(f.updated_at) AS updated_at,
            SUM(f.task_count) AS task_count, SUM(f.completed_task_count) AS completed_task_count,
            SUM(f.running_task_count) AS running_task_count, SUM(f.scheduled_task_count) AS scheduled_task_count,
            SUM(f.planned_task_count) AS planned_task_count, SUM(f.actual_report_count) AS actual_report_count
        FROM batch_progress bp
        JOIN LATERAL (
            SELECT MAX(updated_at) AS updated_at, COUNT(*) AS task_count,
                COUNT(*) FILTER (WHERE upper(status) IN ('COMPLETED','DONE')) AS completed_task_count,
                COUNT(*) FILTER (WHERE upper(status) IN ('RUNNING','IN_PROGRESS','STARTED')) AS running_task_count,
                COUNT(*) FILTER (WHERE plan_status = 'CONFIRMED' OR upper(status) = 'SCHEDULED')
                    AS scheduled_task_count,
                COUNT(*) FILTER (WHERE upper(status) = 'PLANNED') AS planned_task_count,
                COUNT(report_task_id) AS actual_report_count
            FROM task_facts WHERE batch_id = bp.batch_id
        ) f ON TRUE
        GROUP BY bp.tenant_id, bp.production_order_id
    )
    SELECT
        so.id AS sales_order_id,
        so.sales_order_no AS order_no,
        so.remark AS order_remark,
        so.order_date,
        -- 产线监控展示与风险判定都按 ERP 客户交期（订单原始交期），
        -- 不取生产订单的排产承诺交期。
        so.promised_date AS due_date,
        sol.id AS sales_order_line_id,
        sol.quantity AS line_qty,
        po.id AS production_order_id,
        -- 进度与数量的分母只认生产订单量：销售明细行的 quantity 取自 ERP 的
        -- TOTALJING（总经根数），不是米数，拿它当分母会把 2,000 米的单算成 5,360 米。
        po.quantity AS production_order_qty,
        po.production_order_no AS production_order_no,
        p.product_name AS product_name,
        c.customer_name AS customer_name,
        COALESCE(br.batch_qty, 0) AS batch_qty,
        COALESCE(br.material_shortage_qty, 0) AS material_shortage_qty,
        COALESCE(br.material_received_qty, 0) AS material_received_qty,
        COALESCE(br.material_requirement_count, 0) AS material_requirement_count,
        COALESCE(br.all_batches, '[]'::jsonb) AS all_batches,
        COALESCE(tr.batches, '[]'::jsonb) AS batches,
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
     AND upper(COALESCE(sol.status, '')) NOT IN ('CANCELLED', 'CANCELED')
    LEFT JOIN public.xinlan_customer c
      ON c.tenant_id = so.tenant_id AND c.id = so.customer_id
    LEFT JOIN public.xinlan_product p
      ON p.tenant_id = sol.tenant_id AND p.id = sol.product_id
    LEFT JOIN public.xinlan_production_order po
      ON po.tenant_id = sol.tenant_id AND po.sales_order_line_id = sol.id
     AND upper(COALESCE(po.status, '')) NOT IN ('CANCELLED', 'CANCELED')
    LEFT JOIN batch_rollup br
      ON br.tenant_id = po.tenant_id AND br.production_order_id = po.id
    LEFT JOIN task_rollup tr
      ON tr.tenant_id = po.tenant_id AND tr.production_order_id = po.id
    LEFT JOIN LATERAL (
        SELECT f.status AS current_task_status, f.operation_name AS current_operation_name
        FROM task_facts f
        WHERE f.tenant_id = po.tenant_id AND f.production_order_id = po.id
        ORDER BY
            (f.good_qty > 0 OR upper(f.status) IN ('RUNNING','IN_PROGRESS','STARTED','DONE','COMPLETED')) DESC,
            CASE WHEN f.good_qty > 0 OR upper(f.status) IN ('RUNNING','IN_PROGRESS','STARTED','DONE','COMPLETED')
                THEN CASE f.kind WHEN 'weave' THEN 2 WHEN 'dye' THEN 1 ELSE 0 END
                ELSE -COALESCE(f.sequence_no, 0) END DESC,
            f.updated_at DESC NULLS LAST, f.sequence_no DESC, f.task_id DESC
        LIMIT 1
    ) current_task ON TRUE
    WHERE so.tenant_id = :tenant_id
      AND upper(COALESCE(so.status, '')) NOT IN ('CANCELLED', 'CANCELED')
      -- 生产监控通过 production_only 参数只展示已拆分下发的生产订单；
      -- 普通订单进度仍可查看尚未拆单的销售订单。
      AND (:production_only = FALSE OR po.id IS NOT NULL)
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
    return min(Decimal("100"), (completed / planned * 100).quantize(Decimal("0.01")))


def _line_metrics(row: dict) -> dict:
    """单条生产订单的绝对量；百分比由绝对量现算，不能跨行相加。"""

    # 真实接口查询已排除没有生产订单的销售订单；保留历史夹具的回退逻辑，
    # 供旧数据和单元测试兼容，不能影响生产监控接口的新筛选口径。
    if "production_order_qty" in row:
        planned = _decimal(row.get("production_order_qty"))
    elif row.get("production_order_id") is None:
        planned = _decimal(row.get("line_qty"))
    else:
        planned = _decimal(row.get("batch_qty"))
    return {
        "planned": planned,
        "customer_qty": _decimal(row["line_qty"]),
        "completed": min(_decimal(row["completed_qty"]), planned),
        "dye_qty": _decimal(row["dye_qty"]),
        "weave_qty": _decimal(row["weave_qty"]),
        "actual_weave_qty": _decimal(row.get("actual_weave_qty", row["weave_qty"])),
        "shortage": _decimal(row["material_shortage_qty"]),
        "received": _decimal(row["material_received_qty"]),
    }


def _sum_metrics(rows: list[dict]) -> dict:
    """按生产订单去重汇总分母，按销售订单明细行去重汇总客户要求量。

    SQL 的一行就是一个「销售订单明细 × 生产订单」组合：生产订单量只随生产订单
    出现，按生产订单相加即可；明细行量会随同一行拆出的多个生产订单重复返回，
    必须先在明细行内合并。尚未建生产订单的订单分母为 0，进度显示 0，
    由页面提示待建单，不能退回用明细行量凑一个数。
    """

    totals = {key: Decimal("0") for key in _line_metrics(rows[0])}
    po_qty_by_order: dict[object, Decimal] = {}
    unassigned_line_qty: dict[object, Decimal] = {}
    has_production_order = any(row.get("production_order_id") is not None for row in rows)
    line_qty_by_line: dict[object, Decimal] = {}
    for row in rows:
        po_key = row.get("production_order_id") or row["sales_order_id"]
        line_key = row.get("sales_order_line_id") or row["sales_order_id"]
        for key, value in _line_metrics(row).items():
            if key not in {"planned", "customer_qty"}:
                totals[key] += value
        if row.get("production_order_id") is None:
            unassigned_line_qty[line_key] = max(
                unassigned_line_qty.get(line_key, Decimal("0")),
                _decimal(row.get("line_qty")),
            )
        else:
            po_qty_by_order[po_key] = max(
                po_qty_by_order.get(po_key, Decimal("0")),
                _decimal(row.get("production_order_qty", row.get("batch_qty"))),
            )
        line_qty_by_line[line_key] = max(
            line_qty_by_line.get(line_key, Decimal("0")), _decimal(row["line_qty"])
        )
    totals["planned"] = sum(po_qty_by_order.values(), Decimal("0"))
    if not has_production_order:
        totals["planned"] += sum(unassigned_line_qty.values(), Decimal("0"))
    totals["customer_qty"] = sum(line_qty_by_line.values(), Decimal("0"))
    totals["completed"] = min(totals["completed"], totals["planned"])
    return totals


def _join_unique(values: list[str]) -> str | None:
    return "、".join(dict.fromkeys(value for value in values if value)) or None


# 已有实际进度的生产订单优先，其次按任务状态选择当前环节。
_TASK_RANK = {"RUNNING": 0, "IN_PROGRESS": 0, "STARTED": 0, "SCHEDULED": 1, "PLANNED": 2}


def _pick_current_operation(group: list[dict]) -> str | None:
    """同一订单拆成多个生产订单时，优先显示已有织造进度的环节。"""

    ranked = sorted(
        (row for row in group if row.get("current_operation_name")),
        key=lambda row: (
            -int(_decimal(row.get("weave_qty")) > 0),
            -int(_decimal(row.get("dye_qty")) > 0),
            _TASK_RANK.get(str(row.get("current_task_status") or "").upper(), 3),
        ),
    )
    return ranked[0]["current_operation_name"] if ranked else None


def _merge_by_order(rows: list[dict]) -> list[tuple[dict, list[dict]]]:
    """同一销售订单可能有多条明细行，按订单头合并为一条展示。

    数量口径见 _sum_metrics：计划量按生产订单量相加，明细行量不参与。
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
        head["production_order_count"] = len({row["production_order_id"] for row in group if row["production_order_id"]})
        head["product_name"] = _join_unique([row["product_name"] for row in group])
        head["current_operation_name"] = _pick_current_operation(group)
        head["batches"] = [batch for row in group for batch in row.get("batches", [])]
        head["all_batches"] = [batch for row in group for batch in row.get("all_batches", [])]
        head["has_time_estimate"] = any(row.get("has_time_estimate") for row in group)
        head["has_monitor_progress"] = any(row.get("has_monitor_progress") for row in group)
        head["yarn_picking_in_progress"] = any(row.get("yarn_picking_in_progress") for row in group)
        states = [row.get("yarn_material_state") for row in group]
        if any(states):
            head["yarn_material_state"] = (
                "缺料" if "缺料" in states else "已齐套" if all(state == "已齐套" for state in states) else "待核验"
            )
            head["yarn_material_text"] = "；".join(dict.fromkeys(
                row.get("yarn_material_text", "尚有批次未完成纱线核验") for row in group
            ))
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
        ):
            head[field] = sum((_decimal(row.get(field)) for row in group), Decimal("0"))
        updated = [row["updated_at"] for row in group if row["updated_at"]]
        head["updated_at"] = max(updated) if updated else None
        merged_pairs.append((head, group))
    return merged_pairs


def _merge_by_production_order(rows: list[dict]) -> list[tuple[dict, list[dict]]]:
    """按生产订单逐单返回，同时保留销售订单号作为关联字段。"""
    groups: dict[object, list[dict]] = {}
    for row in rows:
        if row.get("production_order_id") is not None:
            groups.setdefault(row["production_order_id"], []).append(row)

    merged_pairs = []
    for group in groups.values():
        head = dict(group[0])
        head["production_order_id"] = group[0]["production_order_id"]
        head["production_order_no"] = group[0]["production_order_no"]
        head["product_name"] = _join_unique([row["product_name"] for row in group])
        head["current_operation_name"] = _pick_current_operation(group)
        head["batches"] = [batch for row in group for batch in row.get("batches", [])]
        head["all_batches"] = [batch for row in group for batch in row.get("all_batches", [])]
        head["has_time_estimate"] = any(row.get("has_time_estimate") for row in group)
        head["has_monitor_progress"] = any(row.get("has_monitor_progress") for row in group)
        head["yarn_picking_in_progress"] = any(row.get("yarn_picking_in_progress") for row in group)
        for field in (
            "line_qty", "batch_qty", "batch_count", "task_count",
            "completed_task_count", "running_task_count", "scheduled_task_count",
            "planned_task_count", "actual_report_count", "material_requirement_count",
        ):
            head[field] = sum((_decimal(row.get(field)) for row in group), Decimal("0"))
        updated = [row["updated_at"] for row in group if row["updated_at"]]
        head["updated_at"] = max(updated) if updated else None
        head["production_order_count"] = 1
        merged_pairs.append((head, group))
    return merged_pairs


def _material_state(row: dict, shortage: Decimal) -> tuple[str, str]:
    """物料需求未同步时不能直接显示为“已齐套”。"""

    if row.get("yarn_material_state"):
        return row["yarn_material_state"], row["yarn_material_text"]
    if shortage > 0:
        return "缺料", "存在未解决的物料缺口"
    if not row.get("production_order_id") or _decimal(row.get("batch_count")) <= 0:
        return "待排产", "尚未建立生产批次，暂无物料齐套结论"
    if _decimal(row.get("material_requirement_count")) <= 0:
        return "待核验", "尚未同步该批次物料需求，不能判定为已齐套"
    return "已齐套", "物料需求已同步且当前无缺口"


def _status(row: dict, actual_completion: bool) -> tuple[str, str]:
    """按订单、排程与实际执行记录确定关键状态。"""

    if not row["production_order_id"] or row["batch_count"] == 0:
        return "待排产", "待排产"
    if actual_completion:
        return "待出货", "成品待出货"
    operation = row.get("current_operation_name")
    if any(row.get(field) for field in (
        "running_task_count", "completed_task_count", "actual_report_count", "actual_weave_qty",
    )):
        return "生产中", operation or "生产中"
    if row.get("yarn_picking_in_progress"):
        return "领纱中", "领纱"
    if row.get("scheduled_task_count"):
        return "已排产", operation or "已排产"
    if row.get("planned_task_count") or row.get("task_count"):
        return "排程中", operation or "排程中"
    return "已建批次", "待排程"


def _risk(due: date, actual_completion: bool, shortage: Decimal) -> tuple[str, str]:
    today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
    if not actual_completion and due < today:
        return "danger", "已超过承诺交期"
    if shortage > 0:
        return "warn", "物料缺口可能影响交期"
    if not actual_completion and (due - today).days <= 3:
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
    dye = _percent(totals["dye_qty"], planned)
    weave = _percent(totals["weave_qty"], planned)
    progress = (
        ((min(totals["dye_qty"], planned) + min(totals["weave_qty"], planned))
         / (planned * 2) * 100).quantize(Decimal("0.01")) if planned > 0 else Decimal("0")
    )
    shortage = totals["shortage"]
    received = totals["received"]
    actual_weave_qty = totals["actual_weave_qty"]
    actual_completion = planned > 0 and actual_weave_qty >= planned
    status, stage_text = _status({**row, "actual_weave_qty": actual_weave_qty}, actual_completion)
    if not row["production_order_id"] or not row["batch_count"]:
        stage_text = "待排产"
    elif row.get("has_monitor_progress"):
        stages = [batch.get("stage", "待排程") for batch in row.get("batches", [])]

        def stage_rank(stage):
            if stage == "织造完成":
                return 4
            if stage == "织造中":
                return 3
            if "染" in stage:
                return 2 if stage.endswith("完成") else 1
            return 0
        stage_text = max(stages, key=stage_rank, default=stage_text)
    elif totals["weave_qty"] > 0:
        stage_text = "织造"
    elif totals["dye_qty"] > 0:
        stage_text = "织造" if "织" in str(row.get("current_operation_name") or "") else "印染"
    material, material_text = _material_state(row, shortage)
    has_actual_report = _decimal(row.get("actual_report_count")) > 0 or actual_weave_qty > 0
    estimated = bool(row.get("has_time_estimate"))
    progress_text = f"{progress}%"
    progress_state = "ESTIMATED" if estimated else "COMPLETED" if progress >= 100 else "REPORTED" if has_actual_report else "UNREPORTED"
    if material == "已齐套":
        purchase_stage = "完成"
    elif not row["production_order_id"] or row["batch_count"] == 0:
        purchase_stage = "待建立批次"
    elif shortage > 0:
        purchase_stage = "缺料"
    elif _decimal(row.get("material_requirement_count")) <= 0:
        purchase_stage = "待核验"
    else:
        purchase_stage = "完成"
    risk, risk_text = _risk(row["due_date"], actual_completion, shortage)
    dye_names = [batch.get("dye_process", "") for batch in row.get("batches", [])]
    dye_name = _join_unique([name for name in dye_names if name != "印染"]) or _dye_name(row.get("current_operation_name"))
    return {
        "sales_order_id": row["sales_order_id"],
        "order": row["order_no"],
        "order_remark": row.get("order_remark"),
        "dye_process": dye_name,
        "production_order_id": row["production_order_id"],
        "mo": row["production_order_no"],
        "production_order_count": int(row.get("production_order_count") or (1 if row.get("production_order_id") else 0)),
        "customer": row["customer_name"],
        "product": row["product_name"] or "未关联产品",
        "qty": planned,
        "customer_qty": totals["customer_qty"],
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
        "source_note": "整体进度由染色和织造各占50%，分母为该销售订单下生产订单量合计（销售明细行量取自 ERP 总经根数，不参与计算）。有效报工优先；无报工且纱线齐套的正式任务按开工至完工时间线性估算米数。缺纱批次两项进度均为0。时间估算不写入实际报工，也不代表已经检验或出货。",
        "batches": row.get("batches", []),
        "stages": [
            _stage("采购", Decimal("0") if purchase_stage != "完成" else planned, planned, purchase_stage),
            _stage("领纱", planned if material == "已齐套" else Decimal("0"), planned, "完成" if material == "已齐套" else material),
            _stage("印染", totals["dye_qty"], planned, "待报工" if not has_actual_report and dye == 0 else "进行中" if dye < 100 else "完成"),
            _stage("织造", totals["weave_qty"], planned, "待报工" if not has_actual_report and weave == 0 else "进行中" if weave < 100 else "完成"),
            _stage("检验", Decimal("0"), planned, "待接入检验实绩"),
            _stage("出货", Decimal("0"), planned, "待安排"),
        ],
        "updated_at": row["updated_at"],
    }


class OrderProgressService:
    """订单进度只读聚合服务，不改变订单、批次或报工数据。"""

    @classmethod
    async def get_list_service(
        cls, session, tenant_id: str, sales_order_no: str | None = None,
        production_only: bool = False,
    ) -> list[dict]:
        async def load() -> list[dict]:
            result = await session.execute(
                _PROGRESS_SQL,
                {
                    "tenant_id": tenant_id,
                    "sales_order_no": f"%{sales_order_no}%" if sales_order_no else None,
                    "production_only": production_only,
                },
            )
            rows = [dict(row) for row in result.mappings().all()]
            # 与联动排产总览共用批量纱线资源读取，不逐订单重复查询，不修改预占。
            from app.plugin.module_xinlan.schedule.mes_dispatch import load_yarn_picking_in_progress
            from app.plugin.module_xinlan.schedule.service import ScheduleService

            batch_nos = {batch["batch_no"] for row in rows for batch in row["all_batches"]}
            picking_batches = await load_yarn_picking_in_progress(session, tenant_id, sorted(batch_nos))
            task_ids = {int(task_id) for row in rows for batch in row.get("batches", [])
                        for task_id in batch.get("dye_task_ids", [])}
            resources, errors = await ScheduleService.get_dye_resources_batch(
                session, tenant_id, sorted(task_ids)
            )
            now = datetime.now(timezone.utc)
            for row in rows:
                row["yarn_picking_in_progress"] = any(
                    batch["batch_no"] in picking_batches for batch in row["all_batches"]
                )
                _attach_yarn_state(row, resources, errors, now=now)
            merger = _merge_by_production_order if production_only else _merge_by_order
            return [_to_output(head, _sum_metrics(group)) for head, group in merger(rows)]

        order_key = sales_order_no or "*"
        mode = "production" if production_only else "sales"
        return await READ_CACHE.get_or_set(
            f"xinlan:order-progress:{tenant_id}:{mode}:{order_key}", load, ttl=3
        )


def _dye_name(operation_name: object) -> str:
    name = str(operation_name or "")
    return "片染" if "片染" in name else "束染" if "束染" in name else "印染"


def _task_progress(task: dict, quantity: Decimal, now: datetime, allow_estimate: bool) -> tuple[Decimal, bool]:
    """有累计报工时优先报工；只有正式任务的有效时窗可以估算。"""
    if task.get("has_report"):
        return min(quantity, max(Decimal(0), _decimal(task.get("good_qty")))), False
    if not allow_estimate or task.get("plan_status") != "CONFIRMED" or task.get("status") not in {
        "SCHEDULED", "RUNNING", "IN_PROGRESS", "STARTED", "COMPLETED", "DONE"
    }:
        return Decimal(0), False

    def parse(value):
        if not value:
            return None
        stamp = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)
    start, end = parse(task.get("start_at")), parse(task.get("end_at"))
    if start is None or end is None or end <= start or now <= start:
        return Decimal(0), False
    fraction = min(Decimal(1), Decimal(str((now - start).total_seconds())) / Decimal(str((end - start).total_seconds())))
    return (quantity * fraction).quantize(Decimal("0.0001")), True


def _attach_yarn_state(row: dict, resources: dict, errors: dict, *, now: datetime | None = None) -> None:
    """逐批次显示链路事实，再按全部批次汇总齐套；未知不能当作已齐套。"""
    now = now or datetime.now(timezone.utc)
    row.setdefault("actual_weave_qty", row.get("weave_qty", 0))
    progress_by_id = {batch["batch_id"]: batch for batch in row.get("batches", [])}
    batches = []
    for base in row.get("all_batches", []):
        batch = {**base, **progress_by_id.get(base["batch_id"], {})}
        task_ids = batch.pop("dye_task_ids", [])
        totals = [resources[task_id]["totals"] for task_id in task_ids if task_id in resources]
        if any(total.get("has_shortage") for total in totals):
            state = "缺料"
        elif (totals and len(totals) == len(task_ids)
              and not any(task_id in errors for task_id in task_ids)
              and all(total.get("requirement_known") for total in totals)):
            state = "已齐套"
        else:
            state = "待核验"
        batch["material"] = state
        batch["dye_qty"] = _decimal(batch.get("dye_qty"))
        batch["weave_qty"] = _decimal(batch.get("weave_qty"))
        quantity = _decimal(batch["quantity"])
        tasks = batch.pop("tasks", [])
        names = list(dict.fromkeys(_dye_name(task.get("operation_name")) for task in tasks if task.get("kind") == "dye"))
        batch["dye_process"] = "、".join(name for name in names if name != "印染") or batch.get("dye_process") or "印染"
        dye_name = batch["dye_process"]
        estimated = False
        if tasks:
            amounts = {"dye": [], "weave": []}
            for task in tasks:
                if task.get("kind") in amounts:
                    amount, used_time = _task_progress(task, quantity, now, state == "已齐套")
                    amounts[task["kind"]].append(amount)
                    estimated = estimated or used_time
            batch["dye_qty"] = max(amounts["dye"], default=Decimal(0))
            batch["weave_qty"] = max(amounts["weave"], default=Decimal(0))
            if batch["weave_qty"] > 0:
                batch["dye_qty"] = quantity
        if state == "缺料":
            batch["dye_qty"] = batch["weave_qty"] = Decimal(0)
            estimated = False
        batch["estimated"] = estimated
        batch["stage"] = (
            "缺纱待补" if state == "缺料" else
            "织造完成" if quantity > 0 and batch["weave_qty"] >= quantity else
            "织造中" if batch["weave_qty"] > 0 else
            f"{dye_name}完成" if quantity > 0 and batch["dye_qty"] >= quantity else
            f"{dye_name}中" if batch["dye_qty"] > 0 else "待开工" if state == "已齐套" else "待核验"
        )
        batch["dye"] = _percent(batch["dye_qty"], _decimal(batch["quantity"]))
        batch["weave"] = _percent(batch["weave_qty"], _decimal(batch["quantity"]))
        batches.append(batch)
    row["batches"] = batches
    if batches:
        row["dye_qty"] = sum((b["dye_qty"] for b in batches), Decimal(0))
        row["weave_qty"] = row["completed_qty"] = sum((b["weave_qty"] for b in batches), Decimal(0))
        row["has_time_estimate"] = any(b["estimated"] for b in batches)
        row["has_monitor_progress"] = True
        row["material_shortage_qty"] = sum(
            (_decimal(resources[task_id]["totals"].get("shortage_qty"))
             for task_id in {task_id for batch in progress_by_id.values() for task_id in batch.get("dye_task_ids", [])}
             if task_id in resources and resources[task_id]["totals"].get("has_shortage")), Decimal(0)
        )
        states = [batch["material"] for batch in batches]
        row["yarn_material_state"] = "缺料" if "缺料" in states else "已齐套" if all(s == "已齐套" for s in states) else "待核验"
        row["yarn_material_text"] = f"共{len(batches)}个生产批次：齐套{states.count('已齐套')}，缺料{states.count('缺料')}，待核验{states.count('待核验')}（同链路纱线口径）"
