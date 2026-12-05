"""Проверки ограничения длины сообщений Telegram."""

import pytest

from app.bot.services.trip_formatter import split_text


@pytest.mark.parametrize("text", ["a" * 25, "東京" * 15, "🌅" * 25])
def test_single_long_line_is_split_without_loss(text: str) -> None:
    """Длинная строка не обходит ограничение размера сообщения."""
    parts = split_text(text, max_length=10)
    assert all(0 < len(part) <= 10 for part in parts)
    assert "".join(parts) == text


def test_long_line_between_regular_lines_keeps_order() -> None:
    """Сохраняет соседние строки и порядок фрагментов длинного описания."""
    text = "Утро\n" + "x" * 25 + "\nВечер"
    parts = split_text(text, max_length=10)
    assert all(0 < len(part) <= 10 for part in parts)
    assert "".join(parts).replace("\n", "") == text.replace("\n", "")


@pytest.mark.parametrize("limit", [0, -1])
def test_nonpositive_limit_is_rejected(limit: int) -> None:
    """Не принимает размер, при котором невозможно разделить текст."""
    with pytest.raises(ValueError, match="positive"):
        split_text("Маршрут", max_length=limit)


@pytest.mark.parametrize("text", ["", "Токио", "Утро\n\nДень\n"])
def test_short_text_is_unchanged(text: str) -> None:
    """Не изменяет текст, уже помещающийся в одно сообщение."""
    assert split_text(text, max_length=20) == [text]


def test_regular_lines_still_split_at_line_boundaries() -> None:
    """Не разрывает обычные строки между сообщениями."""
    assert split_text("Утро\nМузей\nВечер", max_length=11) == [
        "Утро\nМузей",
        "Вечер",
    ]


def test_default_limit_bounds_a_realistic_long_description() -> None:
    """Ограничивает длинное описание при стандартных настройках бота."""
    text = "Описание музея. " * 600
    parts = split_text(text)
    assert len(parts) > 1
    assert all(0 < len(part) <= 3800 for part in parts)
    assert "".join(parts) == text
