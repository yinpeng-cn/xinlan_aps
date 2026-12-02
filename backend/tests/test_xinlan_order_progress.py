from datetime import date
from decimal import Decimal

from app.plugin.module_xinlan.order_progress.service import (
    _PROGRESS_SQL,
    _merge_by_order,
    _sum_metrics,
    _to_output,
)


def _row(**overrides):
    row = {
        "sales_order_id": 1,
        "order_no": "SO-TEST-001",
        "due_date": date(2026, 8, 30),
        "line_qty": Decimal("1000"),
        "production_order_id": 2,
        "production_order_no": "MO-TEST-001",
        "product_name": "测试面料",
        "customer_name": "测试客户",
        "batch_qty": Decimal("1000"),
        "material_shortage_qty": Decimal("20"),
        "material_received_qty": Decimal("5"),
        "dye_qty": Decimal("500"),
        "weave_qty": Decimal("250"),
        "completed_qty": Decimal("300"),
        "updated_at": None,
        "batch_count": 1,
        "task_count": 2,
        "completed_task_count": 0,
    }
    row.update(overrides)
    return row


def _line(order_id: int, qty: str, **overrides) -> dict:
    """一条无生产订单、无报工的明细行。"""

    defaults = {
        "sales_order_id": order_id,
        "line_qty": Decimal(qty),
        "batch_qty": Decimal("0"),
        "production_order_id": None,
        "production_order_no": None,
        "batch_count": 0,
        "task_count": 0,
        "completed_qty": Decimal("0"),
        "dye_qty": Decimal("0"),
        "weave_qty": Decimal("0"),
        "material_shortage_qty": Decimal("0"),
        "material_received_qty": Decimal("0"),
    }
    defaults.update(overrides)
    return _row(**defaults)


def test_progress_output_calculates_stage_percentages_and_material_state() -> None:
    result = _to_output(_row())

    assert result["material"] == "缺料"
    assert result["material_shortage_qty"] == Decimal("20")
    assert result["dye"] == Decimal("50.0")
    assert result["weave"] == Decimal("25.0")
    assert result["progress"] == Decimal("37.5")
    assert result["status"] == "生产中"
    assert result["ship"] == Decimal("0")


def test_progress_output_without_production_batch_is_waiting_for_schedule() -> None:
    result = _to_output(_row(production_order_id=None, production_order_no=None, batch_count=0))

    assert result["status"] == "待排产"
    assert result["stage"] == "待排产"


def test_progress_sql_uses_latest_valid_report_snapshot() -> None:
    sql = str(_PROGRESS_SQL)

    assert "DISTINCT ON (r.tenant_id, r.task_id)" in sql
    assert "r.is_valid = TRUE" in sql
    assert "ORDER BY r.tenant_id, r.task_id, r.reported_at DESC" in sql
    assert "module_xinlan" not in sql


def test_progress_sql_excludes_cancelled_sales_orders_production_orders_batches_and_tasks() -> None:
    sql = str(_PROGRESS_SQL)

    assert "upper(COALESCE(so.status, '')) NOT IN ('CANCELLED', 'CANCELED')" in sql
    assert "upper(COALESCE(po.status, '')) NOT IN ('CANCELLED', 'CANCELED')" in sql
    assert "upper(COALESCE(b.status, '')) NOT IN ('CANCELLED', 'CANCELED')" in sql
    assert "upper(COALESCE(t.status, '')) NOT IN ('CANCELLED', 'CANCELED')" in sql
    assert "upper(COALESCE(sp.status, '')) NOT IN ('CANCELLED', 'CANCELED')" in sql


def test_material_wait_and_shortage_are_not_actual_yarn_picking():
    no_pick = _to_output(_row(
        material_shortage_qty=Decimal("30"), material_received_qty=Decimal("70"),
        material_wait_batch_count=1, task_count=0, completed_task_count=0,
        running_task_count=0, scheduled_task_count=0, planned_task_count=0,
        dye_qty=0, weave_qty=0, completed_qty=0, actual_weave_qty=0,
        actual_report_count=0, yarn_picking_in_progress=False,
    ))
    partial_wms_pick = _to_output(_row(
        material_shortage_qty=Decimal("30"), material_received_qty=Decimal("70"),
        material_wait_batch_count=1, task_count=0, completed_task_count=0,
        running_task_count=0, scheduled_task_count=0, planned_task_count=0,
        dye_qty=0, weave_qty=0, completed_qty=0, actual_weave_qty=0,
        actual_report_count=0, yarn_picking_in_progress=True,
    ))

    assert no_pick["status"] == "已建批次"
    assert no_pick["material"] == "缺料"
    assert partial_wms_pick["status"] == "领纱中"


def test_only_reported_weaving_quantity_at_plan_threshold_is_waiting_for_shipment() -> None:
    estimated_completion = _to_output(_row(
        dye_qty=1000, weave_qty=1000, actual_weave_qty=0,
        actual_report_count=0, has_time_estimate=True,
    ))
    actual_completion = _to_output(_row(
        dye_qty=1000, weave_qty=1000, actual_weave_qty=1000,
        actual_report_count=1,
    ))
    partial_actual = _to_output(_row(
        dye_qty=1000, weave_qty=999, actual_weave_qty=999,
        actual_report_count=1,
    ))

    assert estimated_completion["weave"] == Decimal("100.0")
    assert estimated_completion["status"] != "待出货"
    assert partial_actual["status"] == "生产中"
    assert actual_completion["status"] == "待出货"


def test_merge_by_order_collapses_duplicate_lines() -> None:
    rows = [
        _line(9, "1219.8"),
        _line(9, "1219.8"),
        _line(
            9,
            "1219.8",
            production_order_id=77,
            production_order_no="MO-9",
            batch_qty=Decimal("1219.8"),
            batch_count=1,
            completed_qty=Decimal("500"),
                weave_qty=Decimal("500"),
        ),
    ]

    merged = _merge_by_order(rows)

    assert len(merged) == 1
    head, group = merged[0]
    result = _to_output(head, _sum_metrics(group))
    assert result["qty"] == Decimal("1219.8")
    assert result["mo"] == "MO-9"
    assert result["status"] == "生产中"


def test_merge_by_order_recomputes_percent_from_totals() -> None:
    rows = [
        _line(11, "1000", sales_order_line_id=1, batch_qty=Decimal("1000"), batch_count=1, dye_qty=Decimal("1000"), weave_qty=Decimal("0")),
        _line(11, "1000", sales_order_line_id=2, batch_qty=Decimal("1000"), batch_count=1, dye_qty=Decimal("1000"), weave_qty=Decimal("0")),
    ]

    head, group = _merge_by_order(rows)[0]
    result = _to_output(head, _sum_metrics(group))

    # 两行各 50% 不能相加成 100%，必须按合计数量重算。
    assert result["progress"] == Decimal("50.0")
    assert result["qty"] == Decimal("2000")


def test_merge_by_order_keeps_orders_separate_and_joins_names() -> None:
    merged = _merge_by_order([_line(1, "10"), _line(2, "20")])
    assert len(merged) == 2

    rows = [
        _line(5, "10", product_name="A"),
        _line(5, "10", product_name="B"),
        _line(5, "10", product_name="B"),
    ]
    head, _ = _merge_by_order(rows)[0]
    assert head["product_name"] == "A、B"


def test_merge_by_order_keeps_waiting_status_without_production_order() -> None:
    head, group = _merge_by_order([_line(3, "50", sales_order_line_id=1), _line(3, "50", sales_order_line_id=2)])[0]
    result = _to_output(head, _sum_metrics(group))

    assert result["status"] == "待排产"
    assert result["mo"] is None
    assert result["qty"] == Decimal("100")
