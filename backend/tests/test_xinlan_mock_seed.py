def test_mock_seed_uses_distinct_mock_identity():
    from app.scripts import seed_xinlan_mock_data

    assert seed_xinlan_mock_data.MOCK_TENANT_ID == "mock_tenant"
    assert seed_xinlan_mock_data.MOCK_SOURCE_SYSTEM == "MOCK"
    assert seed_xinlan_mock_data.MOCK_SOURCE_VERSION.startswith("mock-")


def test_mock_seed_covers_required_schedule_input_tables():
    from app.scripts import seed_xinlan_mock_data

    seed_tables = {spec.table_name for spec in seed_xinlan_mock_data.SEED_TABLES}

    assert {
        "xinlan_sales_order_line",
        "xinlan_production_order",
        "xinlan_production_batch",
        "xinlan_product",
        "xinlan_process_route",
        "xinlan_process_operation",
        "xinlan_process_operation_precedence",
        "xinlan_product_resource_mapping",
        "xinlan_machine",
        "xinlan_resource_calendar",
        "xinlan_inventory_lot",
        "xinlan_in_transit_stock",
    }.issubset(seed_tables)


def test_mock_seed_delete_order_removes_children_before_parents():
    from app.scripts import seed_xinlan_mock_data

    delete_order = seed_xinlan_mock_data.DELETE_TABLE_ORDER

    assert delete_order.index("xinlan_production_batch") < delete_order.index(
        "xinlan_production_order"
    )
    assert delete_order.index("xinlan_production_order") < delete_order.index(
        "xinlan_sales_order_line"
    )
    assert delete_order.index("xinlan_sales_order_line") < delete_order.index("xinlan_sales_order")
    assert delete_order.index("xinlan_sales_order") < delete_order.index("xinlan_customer")
    assert delete_order.index("xinlan_process_operation") < delete_order.index("xinlan_process_route")
    assert delete_order.index("xinlan_process_route") < delete_order.index("xinlan_product")
    assert delete_order.index("xinlan_inventory_lot") < delete_order.index("xinlan_material")


def test_mock_seed_calendar_types_match_database_constraint():
    from app.scripts import seed_xinlan_mock_data

    allowed_calendar_types = {"WORK", "REST", "HOLIDAY", "MAINTENANCE", "FAULT", "OVERTIME"}
    calendar_spec = next(
        spec
        for spec in seed_xinlan_mock_data.SEED_TABLES
        if spec.table_name == "xinlan_resource_calendar"
    )

    assert {row["calendar_type"] for row in calendar_spec.rows}.issubset(allowed_calendar_types)
