from decimal import Decimal
from types import SimpleNamespace as NS

import pytest

from app.core.exceptions import CustomException
from app.plugin.module_xinlan.schedule.service import ScheduleService
from app.plugin.module_xinlan.schedule.preparation_windows import preparation_rules
from app.plugin.module_xinlan.schedule.production_rates import ProductionRates
from app.plugin.module_xinlan.schedule.weaving_rates import (
    allocate_beam_meters,
    product_density_picks_per_inch,
    weaving_rate_m_per_min,
)


def operation(**changes):
    return NS(**dict(id=10, quantity_unit='M', duration_mode='FIXED',
                     standard_minutes=60, setup_minutes=0, changeover_minutes=0) | changes)


def machine(**changes):
    return NS(**dict(machine_code='P6', actual_capacity=Decimal('40320'),
                     batch_capacity=Decimal('30000')) | changes)


def test_minimum_continuous_qty_is_used_as_meters_per_day():
    mapping = NS(resource_code='P6', efficiency_factor=1, min_batch_qty=1375)
    assert ScheduleService._machine_minutes(operation(), machine(), Decimal('2000'),
        [mapping], '产品 × 设备实际产能') == 2095


def test_minimum_continuous_qty_and_overhead_apply_once():
    mapping = NS(resource_code='P6', efficiency_factor=Decimal('.5'), min_batch_qty=20000)
    assert ScheduleService._machine_minutes(operation(setup_minutes=10, changeover_minutes=5),
        machine(), Decimal('2000'), [mapping], '产品 × 设备实际产能') == 159


def test_machine_minutes_uses_minimum_continuous_qty_independent_of_basis_label():
    mapping = NS(resource_code='P6', efficiency_factor=Decimal('.5'), min_batch_qty=30000)
    assert ScheduleService._machine_minutes(operation(), machine(), Decimal('2000'),
        [mapping], '设备额定产能') == 96


def test_missing_minimum_continuous_qty_falls_back_to_actual_daily_capacity():
    assert ScheduleService._machine_minutes(operation(), machine(), Decimal('2000'),
        [], '产品 × 设备实际产能') == 72


def test_missing_matrix_capacity_never_uses_fixed_sixty_minutes():
    with pytest.raises(CustomException, match='缺少有效日产能'):
        ScheduleService._machine_minutes(operation(), machine(machine_code='5401',
            actual_capacity=None, batch_capacity=None), Decimal('2000'), [], '产品 × 设备实际产能')


def test_unknown_unit_never_silently_uses_fixed_duration():
    with pytest.raises(CustomException, match='缺少加工计量单位'):
        ScheduleService._machine_minutes(operation(quantity_unit=None), machine(),
            Decimal('2000'), [], '产品 × 设备实际产能')


@pytest.mark.parametrize("efficiency,minutes", [("80", 4725), ("100", 3780)])
def test_weaving_uses_rpm_and_picks_per_inch(efficiency, minutes):
    rate = weaving_rate_m_per_min("500", "50", efficiency)
    weaving = ProductionRates({12: "织造"}, {12: {(7, "028"): rate}})
    result = ScheduleService._machine_minutes(
        operation(operation_id=12, setup_minutes=5, changeover_minutes=10),
        machine(machine_code="028"), Decimal("960"), [], "",
        owner_product_id=7, production_rates=weaving,
    )
    assert result == minutes + 15


@pytest.mark.parametrize("product_id", [7, 12])
def test_dye_uses_machine_speed_for_the_whole_shared_quantity(product_id):
    dye_rates = ProductionRates({101: "片染"}, {}, {101: {"P6": Decimal("28")}})
    assert dye_rates.allows(101, product_id, "p6")
    assert not dye_rates.allows(101, product_id, "P7")
    result = ScheduleService._machine_minutes(
        operation(operation_id=101, setup_minutes=5, changeover_minutes=10),
        machine(), Decimal("4800") + Decimal("4800"), [], "",
        owner_product_id=product_id, production_rates=dye_rates,
    )
    assert result == 343 + 15


@pytest.mark.parametrize("rpm,density", [("0", "50"), ("500", ""), ("500", "NaN")])
def test_invalid_weaving_card_never_falls_back_to_daily_capacity(rpm, density):
    assert weaving_rate_m_per_min(rpm, density, "100") is None
    weaving = ProductionRates({12: "织造"}, {12: {}})
    assert not weaving.allows(12, 7, "028")
    assert weaving.allows(13, 7, "028")
    with pytest.raises(CustomException, match="缺少该产品的有效车速或上机纬密"):
        ScheduleService._machine_minutes(
            operation(operation_id=12), machine(machine_code="028"), Decimal("960"),
            [], "", owner_product_id=7, production_rates=weaving,
        )


@pytest.mark.parametrize(("raw", "expected"), [
    ("8", Decimal("20.32")),
    ("72 根/英寸", Decimal("72")),
    ("8根/厘米", Decimal("20.32")),
    ("40纬/10cm", Decimal("10.160")),
])
def test_product_density_units_are_normalized_to_picks_per_inch(raw, expected):
    assert product_density_picks_per_inch(raw) == expected


@pytest.mark.parametrize("raw", ["待确认8", "-8", "8根/米", "NaN", ""])
def test_invalid_product_density_is_not_parsed_from_partial_text(raw):
    assert product_density_picks_per_inch(raw) is None


def test_weaving_speed_uses_actual_workshop_and_assigned_beam_types():
    rates = ProductionRates(
        operation_labels={12: "织造"},
        by_operation={12: {}},
        weaving_speeds={
            ("二分厂(未来工厂)", "A"): Decimal("500"),
            ("二分厂(未来工厂)", "B"): Decimal("250"),
        },
        weaving_densities={99: Decimal("20.32")},
        weaving_beam_types={99: "UNMATCHED-PARAMETER-TYPE"},
        workshop_names={31: "织造二分厂(未来工厂)"},
    )
    result = ScheduleService._machine_minutes(
        operation(operation_id=12, setup_minutes=5, changeover_minutes=10),
        machine(machine_code="028", workshop_id=31), Decimal("800"), [], "",
        owner_product_id=7, owner_batch_id=99, production_rates=rates,
        beam_allocations=[("A", Decimal("500"), "M"), ("B", Decimal("300"), "M")],
    )
    # A: 500m / 0.625m/min = 800m; B: 300m / 0.3125m/min = 960m.
    assert result == 1775


def test_weaving_does_not_fall_back_to_a_different_workshop_speed():
    rates = ProductionRates(
        operation_labels={12: "织造"},
        by_operation={12: {}},
        weaving_speeds={("三分厂", "A"): Decimal("500")},
        weaving_densities={99: Decimal("20.32")},
        weaving_beam_types={99: "A"},
        workshop_names={31: "织造二分厂"},
    )
    with pytest.raises(CustomException, match="缺少该产品的有效车速或上机纬密"):
        ScheduleService._machine_minutes(
            operation(operation_id=12), machine(machine_code="028", workshop_id=31),
            Decimal("800"), [], "", owner_product_id=7, owner_batch_id=99,
            production_rates=rates,
        )


def test_missing_fixed_beam_type_uses_conservative_speed_from_same_plant():
    rates = ProductionRates(
        operation_labels={12: "织造"},
        by_operation={12: {}},
        weaving_speeds={
            ("二分厂", "FAST"): Decimal("500"),
            ("二分厂", "SLOW"): Decimal("250"),
            ("三分厂", "OTHER"): Decimal("100"),
        },
        weaving_densities={99: Decimal("20.32")},
        workshop_names={31: "织造二分厂"},
    )
    assert rates.allows(
        12, 7, "028", batch_id=99, workshop_name="织造二分厂",
    )
    assert rates.for_machine(
        12, 7, "028", batch_id=99, workshop_name="织造二分厂",
    ) == weaving_rate_m_per_min("250", "20.32", "100")


def test_beam_meter_allocation_uses_each_capacity_only_when_speed_changes():
    assert allocate_beam_meters(800, ["A", "A"], [None, None]) == [
        ("A", Decimal("800")),
    ]
    assert allocate_beam_meters(800, ["A", "B"], [500, 300], ["M", "米"]) == [
        ("A", Decimal("500")), ("B", Decimal("300")),
    ]
    with pytest.raises(ValueError, match="容量不足"):
        allocate_beam_meters(900, ["A", "B"], [500, 300])
    with pytest.raises(ValueError, match="不是米"):
        allocate_beam_meters(800, ["A", "B"], [500, 300], ["M", "根"])


@pytest.mark.parametrize('document', [{}, {'schedule': {'yarn_prep_lead_days': 1}},
    {'draft': {'schedule': {'yarn_prep_lead_days': 1, 'warping_lead_days': 1}}}])
def test_production_requires_explicit_published_leads(document):
    with pytest.raises(ValueError, match='不能自动补默认值'):
        preparation_rules(document, require_explicit=True)


def test_published_zero_is_preserved_and_draft_is_ignored():
    assert preparation_rules({'published': {'schedule': {'yarn_prep_lead_days': 0,
        'warping_lead_days': .25}}, 'draft': {'schedule': {'warping_lead_days': 8}}},
        require_explicit=True) == {'yarn_prep_lead_days': 0, 'warping_lead_days': .25}
