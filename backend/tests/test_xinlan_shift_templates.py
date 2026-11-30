import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.core.exceptions import CustomException
from app.plugin.module_xinlan.resource.schema import ShiftTemplateCreate, ShiftTemplateUpdate
from app.plugin.module_xinlan.resource.service import ResourceService


def shift(name: str, start: str, end: str, break_minutes: int = 0) -> dict:
    return {
        "name": name,
        "start": start,
        "end": end,
        "breakMinutes": break_minutes,
    }


def test_adjacent_shift_boundaries_are_allowed():
    rows = ResourceService._validate_shift_rows([
        shift("早班", "08:00", "16:00", 30),
        shift("晚班", "16:00", "00:00"),
    ])

    assert rows[0]["breakMinutes"] == 30
    assert rows[1]["end"] == "00:00"


def test_overnight_shift_is_allowed():
    assert ResourceService._validate_shift_rows([
        shift("夜班", "20:00", "08:00"),
    ])[0]["name"] == "夜班"


def test_equal_start_and_end_means_full_day():
    assert ResourceService._validate_shift_rows([
        shift("全天", "00:00", "00:00"),
    ])[0]["start"] == "00:00"


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([shift("白班", "08:00", "17:00"), shift("晚班", "16:00", "00:00")], "时间重叠"),
        ([shift("白班", "08:00", "16:00"), shift("白班", "16:00", "00:00")], "名称.*重复"),
        ([shift("全天", "00:00", "00:00"), shift("白班", "08:00", "16:00")], "时间重叠"),
    ],
)
def test_invalid_shift_combinations_are_rejected(rows, message):
    with pytest.raises(CustomException, match=message):
        ResourceService._validate_shift_rows(rows)


def test_dye_template_saves_loom_quantities_and_keeps_them_on_partial_update():
    session = SimpleNamespace()
    session.execute = AsyncMock(side_effect=[
        SimpleNamespace(all=lambda: [("J1", "WS-DY-04")]),
        SimpleNamespace(all=lambda: [("必佳乐", 4)]),
        SimpleNamespace(all=lambda: [("J1", "WS-DY-04")]),
        SimpleNamespace(all=lambda: [("必佳乐", 4)]),
    ])
    session.scalar = AsyncMock(return_value="默认租户")
    session.flush = AsyncMock()
    saved_rows = []
    session.add = saved_rows.append
    quantities = [{"loom_type": "必佳乐", "quantity": 3}]
    data = ShiftTemplateCreate(
        template_code="SIZING",
        template_name="浆染班次",
        shifts=[shift("早班", "08:00", "16:00")],
        scope_code="WS-DY-04",
        dye_machine_codes=["J1"],
        loom_type_quantities=quantities,
    )

    created = asyncio.run(ResourceService.save_shift_template(session, "1", data))
    session.scalar.return_value = saved_rows[0]
    updated = asyncio.run(ResourceService.save_shift_template(
        session, "1", ShiftTemplateUpdate(template_name="浆染早班"), row_id=1,
    ))

    for result in (created, updated):
        assert result["dye_machine_codes"] == ["J1"]
        assert result["dye_workshop_codes"] == ["WS-DY-04"]
        assert result["loom_type_quantities"] == quantities


@pytest.mark.parametrize(
    ("loom_quantities", "message"),
    [
        ([{"loom_type": "必佳乐", "quantity": 5}], "数量应为"),
        ([{"loom_type": "未知型号", "quantity": 1}], "不存在"),
        ([{"loom_type": "必佳乐", "quantity": 3}, {"loom_type": "必佳乐", "quantity": 2}], "重复"),
    ],
)
def test_dye_template_rejects_invalid_loom_quantities(loom_quantities, message):
    session = SimpleNamespace(execute=AsyncMock(side_effect=[
        SimpleNamespace(all=lambda: [("J1", "WS-DY-04")]),
        SimpleNamespace(all=lambda: [("必佳乐", 4)]),
    ]))
    values = {
        "scope_code": "WS-DY-04",
        "dye_machine_codes": ["J1"],
        "loom_type_quantities": loom_quantities,
    }

    with pytest.raises(CustomException, match=message):
        asyncio.run(ResourceService._validate_shift_template_resources(session, "1", values))


@pytest.mark.parametrize("scope_code", ["WS-DY-01", "WS-DY-02"])
def test_dye_template_allows_no_line_when_workshop_has_no_available_line(scope_code):
    session = SimpleNamespace(execute=AsyncMock(side_effect=[
        SimpleNamespace(all=lambda: [("J1", "WS-DY-04")]),
        SimpleNamespace(all=lambda: [("必佳乐", 4)]),
    ]))
    values = {"scope_code": scope_code}

    asyncio.run(ResourceService._validate_shift_template_resources(session, "1", values))

    assert values["dye_machine_codes"] == []
    assert values["dye_workshop_codes"] == [scope_code]


def test_dye_template_requires_line_when_second_piece_dye_workshop_has_available_line():
    session = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(
        all=lambda: [("P9", "WS-DY-02")],
    )))

    with pytest.raises(CustomException, match="请至少选择一条染色线"):
        asyncio.run(ResourceService._validate_shift_template_resources(
            session, "1", {"scope_code": "WS-DY-02"},
        ))
