import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.plugin.module_xinlan.resource.model import CombModel
from app.plugin.module_xinlan.resource.schema import ResourceQuery
from app.plugin.module_xinlan.resource.service import ResourceService


def test_reed_ledger_distinguishes_formal_reservations_from_mounted_stock() -> None:
    def stock(comb_code: str, specification: str, mounted: int = 0) -> CombModel:
        return CombModel(
            comb_code=comb_code,
            comb_no="6.64",
            specification=specification,
            inventory_qty=10,
            in_machine_qty=mounted,
        )

    ledger = [
        (stock("STOCK-ONLY", "6.64-256"), None),
        (stock("MOUNTED-ONLY", "5.9-240", mounted=2), None),
        (stock("FORMAL-A", "2.35 / 4.15 / 3", mounted=4), None),
        (stock("FORMAL-B", "2.35 / 4.15 / 3"), None),
    ]
    session = SimpleNamespace(execute=AsyncMock(side_effect=[
        SimpleNamespace(all=lambda: ledger),
        SimpleNamespace(all=lambda: []),
            SimpleNamespace(all=lambda: [("2.35·4.15·3", 1, 1), ("2.35 · 4.15 · 3", 2, 0), ("6.64-256", 1, 0)]),
    ]))
    query = ResourceQuery(keyword=None, status=None, workshop_id=None)
    rows = asyncio.run(ResourceService.combs(session, "tenant-reeds", query))

    assert [(row["comb_code"], row["mounted_qty"], row["formal_reserved_qty"]) for row in rows] == [
        ("STOCK-ONLY", 0.0, 1.0),
        ("MOUNTED-ONLY", 2.0, 0.0),
        ("FORMAL-A", 4.0, 3.0),
        ("FORMAL-B", 4.0, 3.0),
    ]
    reservation_query = session.execute.await_args
    assert reservation_query.args[1] == {"tenant_id": "tenant-reeds"}
    sql = str(reservation_query.args[0])
    assert "r.resource_type = 'COMB'" in sql
    assert "r.status = 'HELD'" in sql
    assert "t.lock_state = 'LOCKED'" in sql
    assert "r.reserved_from <= CURRENT_TIMESTAMP" in sql
    assert "CURRENT_TIMESTAMP < r.reserved_to" in sql
