import argparse
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import text

from app.core.database import engine

MOCK_TENANT_ID = "mock_tenant"
MOCK_TENANT_NAME = "模拟租户"
MOCK_SOURCE_SYSTEM = "MOCK"
MOCK_SOURCE_VERSION = "mock-20260716"
MOCK_ID_BASE = 990_000_000_000


@dataclass(frozen=True)
class SeedTableSpec:
    table_name: str
    rows: tuple[dict[str, Any], ...]


now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
tomorrow = now + timedelta(days=1)
next_week = now + timedelta(days=7)
next_month = now + timedelta(days=30)

CUSTOMER_ID = MOCK_ID_BASE + 1
PRODUCT_ID = MOCK_ID_BASE + 2
MATERIAL_ID = MOCK_ID_BASE + 3
SALES_ORDER_ID = MOCK_ID_BASE + 4
SALES_ORDER_LINE_ID = MOCK_ID_BASE + 5
WORKSHOP_ID = MOCK_ID_BASE + 6
MACHINE_DYE_ID = MOCK_ID_BASE + 7
MACHINE_WEAVE_ID = MOCK_ID_BASE + 8
OPERATION_DYE_ID = MOCK_ID_BASE + 9
OPERATION_WEAVE_ID = MOCK_ID_BASE + 10
ROUTE_ID = MOCK_ID_BASE + 11
PROCESS_OPERATION_DYE_ID = MOCK_ID_BASE + 12
PROCESS_OPERATION_WEAVE_ID = MOCK_ID_BASE + 13
RESOURCE_MAPPING_DYE_ID = MOCK_ID_BASE + 14
RESOURCE_MAPPING_WEAVE_ID = MOCK_ID_BASE + 15
CALENDAR_DYE_ID = MOCK_ID_BASE + 16
CALENDAR_WEAVE_ID = MOCK_ID_BASE + 17
INVENTORY_LOT_ID = MOCK_ID_BASE + 18
IN_TRANSIT_STOCK_ID = MOCK_ID_BASE + 19
SALES_ORDER_2_ID = MOCK_ID_BASE + 20
SALES_ORDER_LINE_2_ID = MOCK_ID_BASE + 21
MACHINE_WEAVE_2_ID = MOCK_ID_BASE + 22
PRODUCTION_ORDER_ID = MOCK_ID_BASE + 23
PRODUCTION_ORDER_2_ID = MOCK_ID_BASE + 24
PRODUCTION_BATCH_ID = MOCK_ID_BASE + 25
PRODUCTION_BATCH_2_ID = MOCK_ID_BASE + 26
RESOURCE_MAPPING_WEAVE_2_ID = MOCK_ID_BASE + 27
CALENDAR_WEAVE_2_ID = MOCK_ID_BASE + 28
CALENDAR_WEAVE_MAINTENANCE_ID = MOCK_ID_BASE + 29
CALENDAR_WEAVE_RESUME_ID = MOCK_ID_BASE + 30
PRECEDENCE_ID = MOCK_ID_BASE + 31
EQUIPMENT_FAULT_ID = MOCK_ID_BASE + 32


def base_row(id: int) -> dict[str, Any]:
    return {
        "id": id,
        "tenant_id": MOCK_TENANT_ID,
        "tenant_name": MOCK_TENANT_NAME,
        "created_time": now,
        "updated_time": now,
        "created_id": 0,
        "updated_id": 0,
        "version": 1,
    }


SEED_TABLES = (
    SeedTableSpec(
        "xinlan_customer",
        (
            {
                **base_row(CUSTOMER_ID),
                "customer_code": "MOCK-CUST-001",
                "customer_name": "模拟客户一号",
                "customer_level": "A",
                "region_code": "MOCK",
                "priority_score": 90,
                "status": "ACTIVE",
            },
        ),
    ),
    SeedTableSpec(
        "xinlan_product",
        (
            {
                **base_row(PRODUCT_ID),
                "product_code": "MOCK-PROD-001",
                "product_name": "模拟涤纶坯布",
                "specification": "150D/48F",
                "default_color": "深蓝",
                "color_family": "BLUE",
                "dye_type": "DISPERSE",
                "standard_width": Decimal("180.0"),
                "width_unit": "cm",
                "quantity_unit": "m",
                "status": "ACTIVE",
                "source_system": MOCK_SOURCE_SYSTEM,
                "source_version": MOCK_SOURCE_VERSION,
            },
        ),
    ),
    SeedTableSpec(
        "xinlan_material",
        (
            {
                **base_row(MATERIAL_ID),
                "material_code": "MOCK-MAT-001",
                "material_name": "模拟涤纶长丝",
                "material_type": "YARN",
                "specification": "150D",
                "quantity_unit": "kg",
                "status": "ACTIVE",
                "source_system": MOCK_SOURCE_SYSTEM,
                "source_version": MOCK_SOURCE_VERSION,
            },
        ),
    ),
    SeedTableSpec(
        "xinlan_sales_order",
        (
            {
                **base_row(SALES_ORDER_ID),
                "order_no": "MOCK-SO-001",
                "customer_id": CUSTOMER_ID,
                "order_date": now,
                "priority_level": 2,
                "status": "APPROVED",
                "approved_at": now,
                "changed_at": now,
                "source_system": MOCK_SOURCE_SYSTEM,
                "source_version": MOCK_SOURCE_VERSION,
            },
            {
                **base_row(SALES_ORDER_2_ID),
                "order_no": "MOCK-SO-002",
                "customer_id": CUSTOMER_ID,
                "order_date": now,
                "priority_level": 1,
                "status": "APPROVED",
                "approved_at": now,
                "changed_at": now,
                "source_system": MOCK_SOURCE_SYSTEM,
                "source_version": MOCK_SOURCE_VERSION,
            },
        ),
    ),
    SeedTableSpec(
        "xinlan_sales_order_line",
        (
            {
                **base_row(SALES_ORDER_LINE_ID),
                "sales_order_id": SALES_ORDER_ID,
                "line_no": 1,
                "product_id": PRODUCT_ID,
                "specification": "150D/48F",
                "color": "深蓝",
                "quantity": Decimal("1200.0"),
                "quantity_unit": "m",
                "requested_due_at": next_week,
                "planned_due_at": next_week,
                "priority_level": 1,
                "status": "APPROVED",
                "source_line_code": "MOCK-SO-001-1",
            },
            {
                **base_row(SALES_ORDER_LINE_2_ID),
                "sales_order_id": SALES_ORDER_2_ID,
                "line_no": 1,
                "product_id": PRODUCT_ID,
                "specification": "150D/48F",
                "color": "浅蓝",
                "quantity": Decimal("1200.0"),
                "quantity_unit": "m",
                "requested_due_at": tomorrow,
                "planned_due_at": tomorrow,
                "priority_level": 1,
                "status": "APPROVED",
                "source_line_code": "MOCK-SO-002-1",
            },
        ),
    ),
    SeedTableSpec(
        "xinlan_production_order",
        (
            {
                **base_row(PRODUCTION_ORDER_ID),
                "production_order_no": "MOCK-PO-001",
                "sales_order_line_id": SALES_ORDER_LINE_ID,
                "split_proposal_item_id": None,
                "quantity": Decimal("1200.0"),
                "quantity_unit": "m",
                "status": "CONFIRMED",
                "confirmed_by": 0,
                "confirmed_at": now,
            },
            {
                **base_row(PRODUCTION_ORDER_2_ID),
                "production_order_no": "MOCK-PO-002",
                "sales_order_line_id": SALES_ORDER_LINE_2_ID,
                "split_proposal_item_id": None,
                "quantity": Decimal("1200.0"),
                "quantity_unit": "m",
                "status": "CONFIRMED",
                "confirmed_by": 0,
                "confirmed_at": now,
            },
        ),
    ),
    SeedTableSpec(
        "xinlan_workshop",
        (
            {
                **base_row(WORKSHOP_ID),
                "workshop_code": "MOCK-WS-001",
                "workshop_name": "模拟织染车间",
                "workshop_type": "TEXTILE",
                "status": "ACTIVE",
            },
        ),
    ),
    SeedTableSpec(
        "xinlan_machine",
        (
            {
                **base_row(MACHINE_DYE_ID),
                "machine_code": "MOCK-DYE-01",
                "machine_name": "模拟染色机一号",
                "workshop_id": WORKSHOP_ID,
                "production_line_code": "MOCK-LINE-DYE",
                "machine_type": "DYEING",
                "machine_model": "MOCK-DYE-MODEL",
                "batch_capacity": Decimal("1500.0"),
                "capacity_unit": "m",
                "min_width": Decimal("120.0"),
                "max_width": Decimal("220.0"),
                "priority_no": 1,
                "status": "AVAILABLE",
                "source_system": MOCK_SOURCE_SYSTEM,
                "source_version": MOCK_SOURCE_VERSION,
            },
            {
                **base_row(MACHINE_WEAVE_ID),
                "machine_code": "MOCK-WEAVE-01",
                "machine_name": "模拟织机一号",
                "workshop_id": WORKSHOP_ID,
                "production_line_code": "MOCK-LINE-WEAVE",
                "machine_type": "WEAVING",
                "machine_model": "MOCK-WEAVE-MODEL",
                "batch_capacity": Decimal("1300.0"),
                "capacity_unit": "m",
                "min_width": Decimal("120.0"),
                "max_width": Decimal("220.0"),
                "priority_no": 2,
                "status": "AVAILABLE",
                "source_system": MOCK_SOURCE_SYSTEM,
                "source_version": MOCK_SOURCE_VERSION,
            },
            {
                **base_row(MACHINE_WEAVE_2_ID),
                "machine_code": "MOCK-WEAVE-02",
                "machine_name": "模拟织机二号",
                "workshop_id": WORKSHOP_ID,
                "production_line_code": "MOCK-LINE-WEAVE",
                "machine_type": "WEAVING",
                "machine_model": "MOCK-WEAVE-MODEL-2",
                "batch_capacity": Decimal("1300.0"),
                "capacity_unit": "m",
                "min_width": Decimal("120.0"),
                "max_width": Decimal("220.0"),
                "priority_no": 3,
                "status": "AVAILABLE",
                "source_system": MOCK_SOURCE_SYSTEM,
                "source_version": MOCK_SOURCE_VERSION,
            },
        ),
    ),
    SeedTableSpec(
        "xinlan_operation",
        (
            {
                **base_row(OPERATION_DYE_ID),
                "operation_code": "MOCK-OP-DYE",
                "operation_name": "模拟染色",
                "operation_category": "DYEING",
                "status": "ACTIVE",
                "description": "模拟染色工序",
            },
            {
                **base_row(OPERATION_WEAVE_ID),
                "operation_code": "MOCK-OP-WEAVE",
                "operation_name": "模拟织造",
                "operation_category": "WEAVING",
                "status": "ACTIVE",
                "description": "模拟织造工序",
            },
        ),
    ),
    SeedTableSpec(
        "xinlan_process_route",
        (
            {
                **base_row(ROUTE_ID),
                "route_code": "MOCK-ROUTE-001",
                "route_version": "v1",
                "product_id": PRODUCT_ID,
                "effective_from": now,
                "effective_to": next_month,
                "status": "ACTIVE",
                "source_system": MOCK_SOURCE_SYSTEM,
                "source_version": MOCK_SOURCE_VERSION,
            },
        ),
    ),
    SeedTableSpec(
        "xinlan_process_operation",
        (
            {
                **base_row(PROCESS_OPERATION_WEAVE_ID),
                "route_id": ROUTE_ID,
                "operation_id": OPERATION_WEAVE_ID,
                "seq_no": 10,
                "duration_mode": "BY_QUANTITY",
                "standard_qty": Decimal("1200.0"),
                "quantity_unit": "m",
                "standard_minutes": 240,
                "setup_minutes": 30,
                "changeover_minutes": 20,
                "min_transfer_minutes": 60,
                "resource_type": "MACHINE",
                "can_outsource": False,
                "status": "ACTIVE",
            },
            {
                **base_row(PROCESS_OPERATION_DYE_ID),
                "route_id": ROUTE_ID,
                "operation_id": OPERATION_DYE_ID,
                "seq_no": 20,
                "duration_mode": "BY_QUANTITY",
                "standard_qty": Decimal("1200.0"),
                "quantity_unit": "m",
                "standard_minutes": 300,
                "setup_minutes": 45,
                "changeover_minutes": 30,
                "min_transfer_minutes": 60,
                "resource_type": "MACHINE",
                "can_outsource": False,
                "status": "ACTIVE",
            },
        ),
    ),
    SeedTableSpec(
        "xinlan_production_batch",
        (
            {
                **base_row(PRODUCTION_BATCH_ID),
                "batch_no": "MOCK-BATCH-001",
                "production_order_id": PRODUCTION_ORDER_ID,
                "route_id": ROUTE_ID,
                "quantity": Decimal("1200.0"),
                "status": "READY",
                "material_ready_at": now + timedelta(minutes=5),
                "actual_started_at": None,
                "actual_finished_at": None,
            },
            {
                **base_row(PRODUCTION_BATCH_2_ID),
                "batch_no": "MOCK-BATCH-002",
                "production_order_id": PRODUCTION_ORDER_2_ID,
                "route_id": ROUTE_ID,
                "quantity": Decimal("1200.0"),
                "status": "READY",
                "material_ready_at": now + timedelta(minutes=5),
                "actual_started_at": None,
                "actual_finished_at": None,
            },
        ),
    ),
    SeedTableSpec(
        "xinlan_process_operation_precedence",
        (
            {
                **base_row(PRECEDENCE_ID),
                "route_id": ROUTE_ID,
                "predecessor_operation_id": PROCESS_OPERATION_WEAVE_ID,
                "successor_operation_id": PROCESS_OPERATION_DYE_ID,
                "min_lag_minutes": 60,
                "max_lag_minutes": None,
            },
        ),
    ),
    SeedTableSpec(
        "xinlan_equipment_fault",
        (
            {
                **base_row(EQUIPMENT_FAULT_ID),
                "fault_no": "MOCK-FAULT-001",
                "machine_id": MACHINE_WEAVE_ID,
                "fault_at": now + timedelta(minutes=180),
                "expected_recover_at": now + timedelta(minutes=240),
                "actual_recover_at": None,
                "severity": "MEDIUM",
                "status": "ACCEPTED",
                "fault_description": "MOCK scheduled maintenance fault",
                "handled_by": 0,
            },
        ),
    ),
    SeedTableSpec(
        "xinlan_product_resource_mapping",
        (
            {
                **base_row(RESOURCE_MAPPING_WEAVE_ID),
                "product_id": PRODUCT_ID,
                "operation_id": OPERATION_WEAVE_ID,
                "resource_type": "MACHINE",
                "resource_code": "MOCK-WEAVE-01",
                "mapping_type": "ALLOWED",
                "efficiency_factor": Decimal("1.0000"),
                "min_batch_qty": Decimal("100.0"),
                "max_batch_qty": Decimal("1300.0"),
                "effective_from": now,
                "effective_to": next_month,
                "status": "ACTIVE",
            },
            {
                **base_row(RESOURCE_MAPPING_DYE_ID),
                "product_id": PRODUCT_ID,
                "operation_id": OPERATION_DYE_ID,
                "resource_type": "MACHINE",
                "resource_code": "MOCK-DYE-01",
                "mapping_type": "ALLOWED",
                "efficiency_factor": Decimal("1.0000"),
                "min_batch_qty": Decimal("100.0"),
                "max_batch_qty": Decimal("1500.0"),
                "effective_from": now,
                "effective_to": next_month,
                "status": "ACTIVE",
            },
            {
                **base_row(RESOURCE_MAPPING_WEAVE_2_ID),
                "product_id": PRODUCT_ID,
                "operation_id": OPERATION_WEAVE_ID,
                "resource_type": "MACHINE",
                "resource_code": "MOCK-WEAVE-02",
                "mapping_type": "ALLOWED",
                "efficiency_factor": Decimal("0.9000"),
                "min_batch_qty": Decimal("100.0"),
                "max_batch_qty": Decimal("1300.0"),
                "effective_from": now,
                "effective_to": next_month,
                "status": "ACTIVE",
            },
        ),
    ),
    SeedTableSpec(
        "xinlan_resource_calendar",
        (
            {
                **base_row(CALENDAR_WEAVE_ID),
                "resource_type": "MACHINE",
                "resource_code": "MOCK-WEAVE-01",
                "calendar_type": "WORK",
                "start_at": now,
                "end_at": next_month,
                "shift_name": "DAY",
                "reason": "MOCK",
                "source_system": MOCK_SOURCE_SYSTEM,
                "source_version": MOCK_SOURCE_VERSION,
                "status": "ACTIVE",
            },
            {
                **base_row(CALENDAR_DYE_ID),
                "resource_type": "MACHINE",
                "resource_code": "MOCK-DYE-01",
                "calendar_type": "WORK",
                "start_at": now,
                "end_at": next_month,
                "shift_name": "DAY",
                "reason": "MOCK",
                "source_system": MOCK_SOURCE_SYSTEM,
                "source_version": MOCK_SOURCE_VERSION,
                "status": "ACTIVE",
            },
            {
                **base_row(CALENDAR_WEAVE_MAINTENANCE_ID),
                "resource_type": "MACHINE",
                "resource_code": "MOCK-WEAVE-01",
                "calendar_type": "MAINTENANCE",
                "start_at": now + timedelta(minutes=180),
                "end_at": now + timedelta(minutes=240),
                "shift_name": "BLOCKED",
                "reason": "MOCK-MAINTENANCE",
                "source_system": MOCK_SOURCE_SYSTEM,
                "source_version": MOCK_SOURCE_VERSION,
                "status": "ACTIVE",
            },
            {
                **base_row(CALENDAR_WEAVE_RESUME_ID),
                "resource_type": "MACHINE",
                "resource_code": "MOCK-WEAVE-01",
                "calendar_type": "WORK",
                "start_at": now + timedelta(minutes=240),
                "end_at": next_month,
                "shift_name": "DAY-2",
                "reason": "MOCK-RESUME",
                "source_system": MOCK_SOURCE_SYSTEM,
                "source_version": MOCK_SOURCE_VERSION,
                "status": "ACTIVE",
            },
            {
                **base_row(CALENDAR_WEAVE_2_ID),
                "resource_type": "MACHINE",
                "resource_code": "MOCK-WEAVE-02",
                "calendar_type": "WORK",
                "start_at": now + timedelta(minutes=5),
                "end_at": next_month,
                "shift_name": "DAY",
                "reason": "MOCK",
                "source_system": MOCK_SOURCE_SYSTEM,
                "source_version": MOCK_SOURCE_VERSION,
                "status": "ACTIVE",
            },
        ),
    ),
    SeedTableSpec(
        "xinlan_inventory_lot",
        (
            {
                **base_row(INVENTORY_LOT_ID),
                "lot_no": "MOCK-LOT-001",
                "material_id": MATERIAL_ID,
                "warehouse_code": "MOCK-WH",
                "location_code": "MOCK-A01",
                "on_hand_qty": Decimal("500.0"),
                "quality_status": "QUALIFIED",
                "expiry_at": next_month,
                "snapshot_at": now,
                "source_system": MOCK_SOURCE_SYSTEM,
                "source_version": MOCK_SOURCE_VERSION,
                "status": "AVAILABLE",
            },
        ),
    ),
    SeedTableSpec(
        "xinlan_in_transit_stock",
        (
            {
                **base_row(IN_TRANSIT_STOCK_ID),
                "shipment_no": "MOCK-SHIP-001",
                "purchase_order_no": "MOCK-PO-001",
                "material_id": MATERIAL_ID,
                "supplier_code": "MOCK-SUP-001",
                "quantity": Decimal("800.0"),
                "expected_arrival_at": tomorrow,
                "actual_received_qty": Decimal("0.0"),
                "source_system": MOCK_SOURCE_SYSTEM,
                "source_version": MOCK_SOURCE_VERSION,
                "status": "SHIPPED",
            },
        ),
    ),
)


DELETE_TABLE_ORDER = (
    "xinlan_process_operation_precedence",
    "xinlan_equipment_fault",
    "xinlan_production_batch",
    "xinlan_production_order",
    "xinlan_in_transit_stock",
    "xinlan_inventory_lot",
    "xinlan_resource_calendar",
    "xinlan_product_resource_mapping",
    "xinlan_process_operation",
    "xinlan_process_route",
    "xinlan_operation",
    "xinlan_machine",
    "xinlan_workshop",
    "xinlan_sales_order_line",
    "xinlan_sales_order",
    "xinlan_material",
    "xinlan_product",
    "xinlan_customer",
)


def clear_mock_data() -> None:
    with engine.begin() as conn:
        for table_name in DELETE_TABLE_ORDER:
            conn.execute(
                text(f"delete from {table_name} where tenant_id = :tenant_id"),
                {"tenant_id": MOCK_TENANT_ID},
            )


def seed_mock_data() -> None:
    clear_mock_data()
    with engine.begin() as conn:
        for table in SEED_TABLES:
            for row in table.rows:
                columns = tuple(row.keys())
                column_sql = ", ".join(columns)
                value_sql = ", ".join(f":{column}" for column in columns)
                conn.execute(
                    text(f"insert into {table.table_name} ({column_sql}) values ({value_sql})"),
                    row,
                )


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed or clear Xinlan MOCK scheduling data.")
    parser.add_argument(
        "action",
        choices=("seed", "clear"),
        nargs="?",
        default="seed",
        help="seed inserts a fresh MOCK data set; clear removes MOCK data.",
    )
    args = parser.parse_args()

    if args.action == "clear":
        clear_mock_data()
        print(f"Cleared Xinlan MOCK data for tenant_id={MOCK_TENANT_ID}")
    else:
        seed_mock_data()
        print(f"Seeded Xinlan MOCK data for tenant_id={MOCK_TENANT_ID}")


if __name__ == "__main__":
    main()
