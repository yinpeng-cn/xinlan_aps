from datetime import date
from decimal import Decimal

from app.plugin.module_xinlan.order_progress.service import _PROGRESS_SQL, _to_output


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


def test_progress_output_calculates_stage_percentages_and_material_state() -> None:
    result = _to_output(_row())

    assert result["material"] == "缺料"
    assert result["material_shortage_qty"] == Decimal("20")
    assert result["dye"] == Decimal("50.0")
    assert result["weave"] == Decimal("25.0")
    assert result["progress"] == Decimal("30.0")
    assert result["status"] == "备纱中"
    assert result["ship"] == Decimal("0")


def test_progress_output_without_production_batch_is_waiting_for_schedule() -> None:
    result = _to_output(_row(production_order_id=None, production_order_no=None, batch_count=0))

    assert result["status"] == "待排产"
    assert result["stage"] == "待建立生产批次"


def test_progress_sql_uses_latest_valid_report_snapshot() -> None:
    sql = str(_PROGRESS_SQL)

    assert "DISTINCT ON (r.tenant_id, r.task_id)" in sql
    assert "r.is_valid = TRUE" in sql
    assert "ORDER BY r.tenant_id, r.task_id, r.reported_at DESC" in sql
    assert "module_xinlan" not in sql
