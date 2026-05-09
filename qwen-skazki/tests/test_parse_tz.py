import pytest

import generate


def test_parse_tz_30_50_minutes():
    tz = "Количество текста: 30-50 минут чтения"
    lo, hi = generate._parse_tz_reading_minutes(tz)
    assert lo == 30.0
    assert hi == 50.0


def test_parse_tz_single_minutes():
    tz = "15 минут"
    lo, hi = generate._parse_tz_reading_minutes(tz)
    assert lo == 15.0
    assert hi == 15.0


def test_parse_tz_no_match():
    tz = "Жанр: сказка. Идея: про волка."
    lo, hi = generate._parse_tz_reading_minutes(tz)
    assert lo is None
    assert hi is None


def test_parse_tz_empty():
    lo, hi = generate._parse_tz_reading_minutes("")
    assert lo is None
    assert hi is None
