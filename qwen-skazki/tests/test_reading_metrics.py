import pytest

from qwen_skazki.review.reading_metrics_service import (
    word_count,
    reading_time_minutes,
    validate_reading,
    wpm_for_age,
)


def test_word_count_empty():
    assert word_count("") == 0
    assert word_count("   \n\t  ") == 0


def test_word_count_basic():
    assert word_count("один два три") == 3
    assert word_count("Привет, мир!") == 2


def test_reading_time_minutes():
    assert reading_time_minutes("", words_per_minute=150) == 0.0
    assert reading_time_minutes("word " * 150, words_per_minute=150) == 1.0
    assert reading_time_minutes("word " * 300, words_per_minute=150) == 2.0


def test_validate_reading_empty():
    r = validate_reading("", min_words=100)
    assert r.passed is False
    assert any("меньше" in (i or "") for i in r.issues)


def test_validate_reading_min_words_exactly():
    text = "раз " * 800
    r = validate_reading(text, min_words=800)
    assert r.passed is True
    assert r.metrics.word_count == 800


def test_validate_reading_below_min_words():
    text = "раз " * 100
    r = validate_reading(text, min_words=800)
    assert r.passed is False
    assert any("800" in (i or "") for i in r.issues)


def test_validate_reading_target_minutes():
    wpm = 120.0
    text = "слово " * int(20 * wpm)
    r = validate_reading(
        text,
        min_words=100,
        target_reading_minutes_min=30.0,
        age=9,
        words_per_minute=wpm,
    )
    assert r.passed is False
    assert any("время чтения меньше" in (i or "").lower() for i in r.issues)


def test_wpm_for_age():
    assert wpm_for_age(5) == 80.0
    assert wpm_for_age(9) == 120.0
    assert wpm_for_age(12) == 150.0
    assert wpm_for_age(15) == 180.0
