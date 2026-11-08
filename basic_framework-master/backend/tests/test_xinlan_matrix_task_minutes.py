from decimal import Decimal
from types import SimpleNamespace as NS

import pytest

from app.core.exceptions import CustomException
from app.plugin.module_xinlan.schedule.service import ScheduleService
from app.plugin.module_xinlan.schedule.preparation_windows import preparation_rules


def operation(**changes):
    return NS(**dict(id=10, quantity_unit='M', duration_mode='FIXED',
                     standard_minutes=60, setup_minutes=0, changeover_minutes=0) | changes)


def machine(**changes):
    return NS(**dict(machine_code='P6', actual_capacity=Decimal('40320'),
                     batch_capacity=Decimal('30000')) | changes)


def test_fixed_route_uses_actual_matrix_capacity_not_default_or_minimum_batch():
    mapping = NS(resource_code='P6', efficiency_factor=1, min_batch_qty=1375)
    assert ScheduleService._machine_minutes(operation(), machine(), Decimal('2000'),
        [mapping], '产品 × 设备实际产能') == 72


def test_matrix_efficiency_and_overhead_apply_once():
    mapping = NS(resource_code='P6', efficiency_factor=Decimal('.5'), min_batch_qty=1)
    assert ScheduleService._machine_minutes(operation(setup_minutes=10, changeover_minutes=5),
        machine(), Decimal('2000'), [mapping], '产品 × 设备实际产能') == 158


def test_rated_basis_uses_explicit_rated_column():
    mapping = NS(resource_code='P6', efficiency_factor=Decimal('.5'), min_batch_qty=1)
    assert ScheduleService._machine_minutes(operation(), machine(), Decimal('2000'),
        [mapping], '设备额定产能') == 96


def test_missing_matrix_capacity_never_uses_fixed_sixty_minutes():
    with pytest.raises(CustomException, match='缺少有效日产能'):
        ScheduleService._machine_minutes(operation(), machine(machine_code='5401',
            actual_capacity=None, batch_capacity=None), Decimal('2000'), [], '产品 × 设备实际产能')


def test_unknown_unit_never_silently_uses_fixed_duration():
    with pytest.raises(CustomException, match='缺少加工计量单位'):
        ScheduleService._machine_minutes(operation(quantity_unit=None), machine(),
            Decimal('2000'), [], '产品 × 设备实际产能')


@pytest.mark.parametrize('document', [{}, {'schedule': {'yarn_prep_lead_days': 1}},
    {'draft': {'schedule': {'yarn_prep_lead_days': 1, 'warping_lead_days': 1}}}])
def test_production_requires_explicit_published_leads(document):
    with pytest.raises(ValueError, match='不能自动补默认值'):
        preparation_rules(document, require_explicit=True)


def test_published_zero_is_preserved_and_draft_is_ignored():
    assert preparation_rules({'published': {'schedule': {'yarn_prep_lead_days': 0,
        'warping_lead_days': .25}}, 'draft': {'schedule': {'warping_lead_days': 8}}},
        require_explicit=True) == {'yarn_prep_lead_days': 0, 'warping_lead_days': .25}
