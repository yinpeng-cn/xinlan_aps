import asyncio
from decimal import Decimal
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.plugin.module_xinlan.production_batch.controller import (
    WorkshopEfficiencySchema,
    list_workshop_efficiencies_controller,
    save_workshop_efficiency_controller,
)
from app.plugin.module_xinlan.schedule.production_rates import ProductionRates
from app.plugin.module_xinlan.schedule.service import ScheduleService
from app.plugin.module_xinlan.schedule.weaving_rates import weaving_rate_m_per_min


def test_workshop_efficiency_get_is_tenant_scoped():
    rows = [{
        "workshop_id": "17", "workshop_type": "dye",
        "workshop_name": "染色一车间", "efficiency": Decimal("82.50"),
    }]
    session = NS(execute=AsyncMock())
    result = Mock()
    result.mappings.return_value.all.return_value = rows
    session.execute.return_value = result

    response = asyncio.run(list_workshop_efficiencies_controller(
        session, NS(tenant_id="tenant-a")
    ))

    assert response.data == {"rows": rows}
    sql, params = session.execute.call_args.args
    assert "WHERE w.tenant_id = :tenant_id" in str(sql)
    assert params == {"tenant_id": "tenant-a"}


def test_workshop_efficiency_put_updates_only_classified_workshop_and_commits():
    session = NS(execute=AsyncMock(), commit=AsyncMock())
    result = Mock()
    result.mappings.return_value.one_or_none.return_value = {
        "workshop_id": "17", "efficiency": Decimal("82.50"),
    }
    session.execute.return_value = result
    data = WorkshopEfficiencySchema(workshop_id=17, efficiency=Decimal("82.50"))

    response = asyncio.run(save_workshop_efficiency_controller(
        data, session, NS(tenant_id="tenant-a")
    ))

    assert response.data == {"workshop_id": "17", "efficiency": Decimal("82.50")}
    sql, params = session.execute.call_args.args
    sql_text = str(sql)
    assert "w.tenant_id = :tenant_id AND w.id = :workshop_id" in sql_text
    assert "RETURNING w.id::text AS workshop_id" in sql_text
    assert params == {
        "tenant_id": "tenant-a", "workshop_id": 17,
        "efficiency": Decimal("82.50"),
    }
    session.commit.assert_awaited_once()


def test_workshop_efficiency_put_rejects_unclassified_or_missing_workshop():
    session = NS(execute=AsyncMock(), commit=AsyncMock())
    result = Mock()
    result.mappings.return_value.one_or_none.return_value = None
    session.execute.return_value = result
    data = WorkshopEfficiencySchema(workshop_id=999, efficiency=Decimal("100"))

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(save_workshop_efficiency_controller(
            data, session, NS(tenant_id="tenant-a")
        ))

    assert exc_info.value.status_code == 404
    session.commit.assert_not_awaited()


@pytest.mark.parametrize("efficiency", [Decimal("0.99"), Decimal("120.01")])
def test_workshop_efficiency_put_validates_percent_bounds(efficiency):
    with pytest.raises(ValidationError):
        WorkshopEfficiencySchema(workshop_id=17, efficiency=efficiency)


def test_machine_minutes_uses_each_machines_own_workshop_efficiency():
    rates = ProductionRates(
        operation_labels={101: "片染"},
        by_operation={},
        dye_by_operation={101: {"DYE-1": Decimal("28"), "DYE-2": Decimal("28")}},
        workshop_efficiencies={11: Decimal("80"), 22: Decimal("100")},
    )
    operation = NS(
        operation_id=101, quantity_unit="M", setup_minutes=0, changeover_minutes=0,
    )
    machines = [
        NS(machine_code="DYE-1", workshop_id=11),
        NS(machine_code="DYE-2", workshop_id=22),
    ]

    minutes = [
        ScheduleService._machine_minutes(
            operation, machine, Decimal("2800"), [], "", production_rates=rates,
        )
        for machine in machines
    ]

    assert minutes == [125, 100]


def test_weaving_minutes_uses_machine_workshop_efficiency_and_defaults_to_100_percent():
    rate = weaving_rate_m_per_min("500", "50", "100")
    operation = NS(
        operation_id=12, quantity_unit="M", setup_minutes=0, changeover_minutes=0,
    )
    machine = NS(machine_code="028", workshop_id=31)

    reduced_efficiency = ProductionRates(
        operation_labels={12: "织造"},
        by_operation={12: {(7, "028"): rate}},
        workshop_efficiencies={31: Decimal("80")},
    )
    default_efficiency = ProductionRates(
        operation_labels={12: "织造"},
        by_operation={12: {(7, "028"): rate}},
    )

    assert ScheduleService._machine_minutes(
        operation, machine, Decimal("960"), [], "", owner_product_id=7,
        production_rates=reduced_efficiency,
    ) == 4725
    assert ScheduleService._machine_minutes(
        operation, machine, Decimal("960"), [], "", owner_product_id=7,
        production_rates=default_efficiency,
    ) == 3780
