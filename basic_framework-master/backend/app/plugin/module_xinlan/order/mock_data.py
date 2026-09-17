"""营销系统拆单结果的 mock 数据。

当 settings.MARKETING_MOCK=true 或 MARKETING_BASE_URL 为空时，
MarketingClient.fetch_split_result 从此字典返回示例数据。

拿到真实营销系统 swagger 后，此文件可删除或保留作为离线测试用。
每个示例的字段必须与 MarketingSplitResultSchema 严格对齐。

新增 mock 订单只需复制一个条目并改字段。
"""

MOCK_SPLIT_RESULTS: dict[str, dict] = {
    "SO-MOCK-001": {
        "sales_order_no": "SO-MOCK-001",
        "customer_id": 1,
        "order_date": "2026-09-17",
        "promised_date": "2026-10-17",
        "priority_level": 3,
        "status": "PENDING",
        "source_version": "V1",
        "remark": "mock 订单：1 个客户、2 条明细、4 个生产订单",
        "lines": [
            {
                "line_no": 1,
                "product_id": 1,
                "color_code": "BLUE",
                "quantity": "2400.000",
                "quantity_unit": "M",
                "status": "PENDING",
                "route_id": 1,
                "route_version": "V1",
                "technical_owner_name": "工艺工程师",
                "production_orders": [
                    {
                        "production_order_no": "PO-MOCK-001-001",
                        "quantity": "1200.000",
                        "quantity_unit": "M",
                        "status": "DRAFT",
                    },
                    {
                        "production_order_no": "PO-MOCK-001-002",
                        "quantity": "1200.000",
                        "quantity_unit": "M",
                        "status": "DRAFT",
                    },
                ],
            },
            {
                "line_no": 2,
                "product_id": 2,
                "color_code": "RED",
                "quantity": "600.000",
                "quantity_unit": "M",
                "status": "PENDING",
                "route_id": 2,
                "route_version": "V1",
                "technical_owner_name": "工艺工程师",
                "production_orders": [
                    {
                        "production_order_no": "PO-MOCK-001-003",
                        "quantity": "300.000",
                        "quantity_unit": "M",
                        "status": "DRAFT",
                    },
                    {
                        "production_order_no": "PO-MOCK-001-004",
                        "quantity": "300.000",
                        "quantity_unit": "M",
                        "status": "DRAFT",
                    },
                ],
            },
        ],
    },
    "SO-MOCK-002": {
        "sales_order_no": "SO-MOCK-002",
        "customer_id": 1,
        "order_date": "2026-09-17",
        "promised_date": "2026-10-20",
        "priority_level": 2,
        "status": "PENDING",
        "source_version": "V1",
        "remark": "mock 订单：用于测试重复拉取覆盖语义",
        "lines": [
            {
                "line_no": 1,
                "product_id": 1,
                "color_code": "BLUE",
                "quantity": "1800.000",
                "quantity_unit": "M",
                "status": "PENDING",
                "route_id": 1,
                "route_version": "V1",
                "technical_owner_name": "工艺工程师",
                "production_orders": [
                    {
                        "production_order_no": "PO-MOCK-002-001",
                        "quantity": "900.000",
                        "quantity_unit": "M",
                        "status": "DRAFT",
                    },
                    {
                        "production_order_no": "PO-MOCK-002-002",
                        "quantity": "900.000",
                        "quantity_unit": "M",
                        "status": "DRAFT",
                    },
                ],
            },
        ],
    },
}
