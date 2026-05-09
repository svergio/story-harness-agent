from unittest.mock import MagicMock, patch

import pytest

from qwen_skazki.review.review_script_service import (
    _script_heuristics,
    _truncate_script_for_review,
    review_script,
    SCRIPT_REVIEW_HEAD,
    SCRIPT_REVIEW_MAX_CHARS,
    SCRIPT_REVIEW_TAIL,
)


def test_truncate_script_for_review_short():
    short = "a" * (SCRIPT_REVIEW_MAX_CHARS - 1)
    assert _truncate_script_for_review(short) == short


def test_truncate_script_for_review_long():
    long_text = "а " * (SCRIPT_REVIEW_MAX_CHARS // 2 + 1000)
    out = _truncate_script_for_review(long_text)
    assert len(out) < len(long_text)
    assert "[... опущено ...]" in out
    head = long_text[:SCRIPT_REVIEW_HEAD].rstrip()
    tail = long_text[-SCRIPT_REVIEW_TAIL:].lstrip()
    assert out.startswith(head) or (not head and out.startswith("[..."))
    assert out.rstrip().endswith(tail.rstrip()) or (not tail and "[..." in out)


def test_script_heuristics_empty():
    score, problems = _script_heuristics("", min_words_script=5)
    assert score == 0
    assert "Пустой сценарий" in problems


def test_script_heuristics_has_prologue_chapter_dialogue():
    text = (
        "Пролог. Жили-были. Глава 1. Однажды. — Привет, сказал зайчик. Глава 2. Потом. — Пока. "
        "Ещё слов для длины. " * 5
    )
    score, problems = _script_heuristics(text, min_words_script=5)
    assert score >= 6
    assert "пролог" in text.lower() and "глава" in text.lower()
    assert "—" in text


def test_script_heuristics_no_chapter():
    text = "Какой-то текст без явной структуры. — Реплика. Ещё слова."
    score, problems = _script_heuristics(text, min_words_script=5)
    assert "структур" in problems or score < 10


def test_script_heuristics_no_dialogue():
    text = "Пролог. Глава 1. Текст без реплик. Глава 2. Тоже."
    score, problems = _script_heuristics(text, min_words_script=5)
    assert "реплик" in problems or "диалогов" in problems or score < 10


def test_script_heuristics_cjk_localization_penalty():
    text = (
        "Пролог. Глава 1. Нормальный русский текст. Глава 2. "
        "的陆元宝重正人他们季炸茉秀建 ещё слова. " * 3
    )
    score, problems = _script_heuristics(text, min_words_script=5)
    assert "иероглиф" in problems or "локализация" in problems or "других языков" in problems
    assert score <= 7


def test_script_heuristics_min_words_penalty():
    text = "Пролог. Глава 1. — Редкая реплика. Мало слов."
    score, problems = _script_heuristics(text, min_words_script=400)
    assert "меньше минимума" in problems or score < 10


@patch("qwen_skazki.review.review_script_service.chat_generate_text")
def test_review_script_valid_json_from_llm(mock_chat):
    mock_chat.return_value = '{"score": 8, "pass": true, "reasons": "ok", "feedback": "add dialogue"}'
    script = "Пролог. Глава 1. — Реплика. Глава 2. — Ещё. " + " слово" * 200
    llm = MagicMock()
    r = review_script(llm, script=script, tz_prompt="ТЗ", age=9, min_score=6, min_words_script=100)
    assert r.score == 8
    assert r.pass_ok is True
    assert "add dialogue" in r.feedback
    mock_chat.assert_called_once()


@patch("qwen_skazki.review.review_script_service.chat_generate_text")
def test_review_script_empty_llm_response(mock_chat):
    mock_chat.return_value = ""
    script = "Пролог. Глава 1. — Реплика. Глава 2. " + " слово" * 200
    llm = MagicMock()
    r = review_script(llm, script=script, tz_prompt="ТЗ", age=9, min_score=6, min_words_script=100)
    assert r.word_count >= 200
    mock_chat.assert_called_once()


@patch("qwen_skazki.review.review_script_service.chat_generate_text")
def test_review_script_invalid_json_fallback(mock_chat):
    mock_chat.return_value = "not json at all"
    script = "Пролог. Глава 1. — Реплика. Глава 2. " + " слово" * 200
    llm = MagicMock()
    r = review_script(llm, script=script, tz_prompt="ТЗ", age=9, min_score=6, min_words_script=100)
    assert r.word_count >= 200
    mock_chat.assert_called_once()
