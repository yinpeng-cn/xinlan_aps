import pytest

from app.core.exceptions import CustomException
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
