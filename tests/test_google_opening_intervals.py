"""Проверки непрерывных интервалов Google и доступности периода дня."""

from typing import Any

import pytest

from app.schemas.google_places import GoogleOpeningHours
from app.services.google_places import format_google_opening_hours
from app.services.opening_hours import infer_available_periods


def period(day: int, start: tuple[int, int], end: tuple[int, int]) -> dict[str, Any]:
    """Создаёт период в формате внешнего API."""
    return {
        "open": {"day": day, "hour": start[0], "minute": start[1]},
        "close": {"day": day, "hour": end[0], "minute": end[1]},
    }


@pytest.mark.parametrize(
    ("periods", "expected", "availability"),
    [
        (
            [period(1, (18, 0), (18, 30)), period(1, (18, 30), (19, 0))],
            "Mo 18:00-19:00",
            ("evening",),
        ),
        (
            [period(1, (18, 0), (19, 0)), period(1, (18, 30), (20, 0))],
            "Mo 18:00-20:00",
            ("evening",),
        ),
        (
            [period(1, (18, 0), (18, 30)), period(1, (18, 45), (19, 15))],
            "Mo 18:00-18:30,18:45-19:15",
            (),
        ),
        (
            [period(1, (18, 0), (19, 0)), period(1, (18, 0), (19, 0))],
            "Mo 18:00-19:00",
            ("evening",),
        ),
        (
            [period(1, (18, 0), (20, 0)), period(1, (18, 30), (19, 0))],
            "Mo 18:00-20:00",
            ("evening",),
        ),
        (
            [period(1, (18, 30), (19, 0)), period(1, (18, 0), (18, 30))],
            "Mo 18:00-19:00",
            ("evening",),
        ),
        (
            [period(1, (18, 0), (18, 30)), period(2, (18, 30), (19, 0))],
            "Mo 18:00-18:30; Tu 18:30-19:00",
            (),
        ),
        (
            [
                {"open": {"day": 5, "hour": 23}, "close": {"day": 6, "hour": 1}},
                period(6, (1, 0), (2, 0)),
            ],
            "Fr 23:00-24:00; Sa 00:00-02:00",
            ("evening",),
        ),
        ([], None, None),
    ],
)
def test_google_intervals_preserve_daily_open_time(
    periods: list[dict[str, Any]],
    expected: str | None,
    availability: tuple[str, ...] | None,
) -> None:
    """Сохраняет объединённое время работы, не заполняя перерывы и соседние дни."""
    hours = GoogleOpeningHours.model_validate({"periods": periods})
    original = hours.model_dump()
    result = format_google_opening_hours(hours)
    assert result == expected
    assert infer_available_periods(result) == availability
    assert hours.model_dump() == original
