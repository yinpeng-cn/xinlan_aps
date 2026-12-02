from decimal import Decimal
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS

from app.plugin.module_xinlan.schedule.production_rates import ProductionRates
from app.plugin.module_xinlan.schedule.service import (
    _resource_failure_diagnostics,
    _work_calendar_machine_codes,
    _weaving_rate_edit_options,
)


def diagnose(**changes):
    values = {
        "label": "织造",
        "product_id": 7,
        "route_id": 10,
        "operation_id": 12,
        "has_mapping": True,
        "has_mapped_machine": True,
        "missing_rate": False,
        "missing_calendar_machine_codes": [],
        "rate_code": "MISSING_WEAVING_RATE_OR_DENSITY",
        "rate_detail": "缺少该产品的有效车速或上机纬密",
        "rate_machine_codes": [],
    }
    values.update(changes)
    return _resource_failure_diagnostics(**values)


def test_missing_product_operation_mapping_has_actionable_diagnostic():
    assert diagnose(has_mapping=False) == [{
        "code": "MISSING_PRODUCT_OPERATION_DEVICE_MAPPING",
        "detail": "未找到该产品或同面料类别产品的有效工序设备映射",
        "entity": {
            "type": "product_operation_resource_mapping",
            "product_id": 7,
            "operation_id": 12,
        },
        "action": "EDIT_PRODUCT_OPERATION_DEVICE_MAPPING",
    }]


def test_mapped_operation_without_active_eligible_machine_is_distinguished():
    assert diagnose(has_mapped_machine=False) == [{
        "code": "NO_ACTIVE_MAPPED_MACHINE",
        "detail": "映射设备中没有符合工序资源类型且可用的设备",
        "entity": {
            "type": "machine_mapping",
            "product_id": 7,
            "operation_id": 12,
        },
        "action": "REVIEW_PRODUCT_OPERATION_DEVICE_MAPPING",
    }]


def test_missing_non_weaving_operation_rate_preserves_specific_code_and_detail():
    assert diagnose(
        label="片染",
        missing_rate=True,
        rate_code="MISSING_OPERATION_RATE",
        rate_detail="缺少片染设备车速",
    ) == [{
        "code": "MISSING_OPERATION_RATE",
        "detail": "缺少片染设备车速",
        "entity": {
            "type": "dye_workshop_speed",
            "product_id": 7,
            "route_id": 10,
            "operation_id": 12,
            "machine_codes": [],
        },
        "action": "EDIT_DYE_WORKSHOP_SPEED",
    }]


def test_missing_work_calendar_identifies_only_affected_mapped_machines():
    assert diagnose(missing_calendar_machine_codes=["028", "P6"]) == [{
        "code": "MISSING_MACHINE_WORK_CALENDAR",
        "detail": "部分映射设备在当前排产视界内没有有效工作日历",
        "entity": {
            "type": "machine_work_calendar",
            "machine_codes": ["028", "P6"],
        },
        "action": "EDIT_MACHINE_WORK_CALENDAR",
    }]


def test_missing_weaving_speed_points_to_workshop_speed_and_affected_machines():
    assert diagnose(
        missing_rate=True,
        rate_code="MISSING_WEAVING_SPEED",
        rate_detail="映射织机所属车间缺少适用轴型的有效织造车速",
        rate_machine_codes=["028", "P6"],
    ) == [{
        "code": "MISSING_WEAVING_SPEED",
        "detail": "映射织机所属车间缺少适用轴型的有效织造车速",
        "entity": {
            "type": "workshop_weaving_speed",
            "product_id": 7,
            "route_id": 10,
            "operation_id": 12,
            "machine_codes": ["028", "P6"],
        },
        "action": "EDIT_WORKSHOP_WEAVING_SPEED",
    }]


def test_weaving_speed_diagnostic_exposes_only_relevant_workshop_beam_choices():
    rates = ProductionRates(
        operation_labels={12: "织造"},
        by_operation={12: {}},
        weaving_speeds={
            ("二分厂", "A"): Decimal("500"),
            ("二分厂", "B"): Decimal("300"),
            ("三分厂", "C"): Decimal("200"),
        },
        workshop_names={31: "织造二分厂", 32: "织造三分厂"},
    )

    assert _weaving_rate_edit_options(
        [
            NS(machine_code="028", workshop_id=31),
            NS(machine_code="P6", workshop_id=31),
        ],
        7,
        rates,
    ) == [{
        "workshop": "织造二分厂",
        "machine_codes": ["028", "P6"],
        "beam_type": None,
        "beam_types": ["A", "B"],
    }]


def test_work_calendar_snapshot_uses_active_work_rows_intersecting_the_horizon():
    epoch = datetime(2026, 11, 1, tzinfo=timezone.utc)
    horizon = 24 * 60
    rows = [
        NS(resource_code="CURRENT", calendar_type="WORK", status="ACTIVE",
           start_at=epoch, end_at=epoch + timedelta(hours=2)),
        NS(resource_code="DEFAULT_ACTIVE", calendar_type="WORK", status=None,
           start_at=epoch + timedelta(hours=23), end_at=None),
        NS(resource_code="OTHER_TYPE", calendar_type="MAINTENANCE", status="ACTIVE",
           start_at=epoch, end_at=epoch + timedelta(hours=1)),
        NS(resource_code="DISABLED", calendar_type="WORK", status="DISABLED",
           start_at=epoch, end_at=epoch + timedelta(hours=1)),
        NS(resource_code="ENDS_AT_EPOCH", calendar_type="WORK", status="ACTIVE",
           start_at=epoch - timedelta(hours=1), end_at=epoch),
        NS(resource_code="STARTS_AT_HORIZON", calendar_type="WORK", status="ACTIVE",
           start_at=epoch + timedelta(days=1), end_at=epoch + timedelta(days=2)),
    ]

    assert _work_calendar_machine_codes(rows, epoch, horizon) == {
        "CURRENT", "DEFAULT_ACTIVE",
    }


def test_missing_weaving_density_points_to_product_route_parameters():
    assert diagnose(
        missing_rate=True,
        rate_code="MISSING_WEAVING_DENSITY",
        rate_detail="该产品工艺卡缺少有效上机纬密",
        rate_machine_codes=["028"],
    ) == [{
        "code": "MISSING_WEAVING_DENSITY",
        "detail": "该产品工艺卡缺少有效上机纬密",
        "entity": {
            "type": "product_route_process_parameters",
            "product_id": 7,
            "route_id": 10,
            "operation_id": 12,
            "machine_codes": ["028"],
        },
        "action": "EDIT_PRODUCT_ROUTE_PROCESS_PARAMETERS",
    }]


def test_diagnostics_can_report_missing_rate_and_calendar_together():
    diagnostics = diagnose(
        missing_rate=True,
        rate_code="MISSING_WEAVING_DENSITY",
        rate_detail="该产品工艺卡缺少有效上机纬密",
        missing_calendar_machine_codes=["028"],
    )

    assert [item["code"] for item in diagnostics] == [
        "MISSING_WEAVING_DENSITY",
        "MISSING_MACHINE_WORK_CALENDAR",
    ]


def test_unexplained_candidate_failure_gets_generic_review_diagnostic():
    assert diagnose() == [{
        "code": "NO_ELIGIBLE_MACHINE",
        "detail": "映射设备未通过工序能力与排产日历校验",
        "entity": {
            "type": "product_operation_resource_mapping",
            "product_id": 7,
            "operation_id": 12,
        },
        "action": "REVIEW_SCHEDULING_CONFIGURATION",
    }]
