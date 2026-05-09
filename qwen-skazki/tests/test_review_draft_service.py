from unittest.mock import MagicMock, patch

import pytest

from qwen_skazki.review.review_draft_service import (
    _quick_heuristics,
    _truncate_for_review,
    review_draft,
    REVIEW_HEAD_CHARS,
    REVIEW_MAX_CHARS,
    REVIEW_TAIL_CHARS,
)


def test_truncate_for_review_short():
    short = "a" * (REVIEW_MAX_CHARS - 1)
    assert _truncate_for_review(short) == short


def test_truncate_for_review_long():
    long_text = "а " * (REVIEW_MAX_CHARS // 2 + 1000)
    out = _truncate_for_review(long_text)
    assert len(out) < len(long_text)
    assert "[... опущено для ревью" in out
    head = long_text[:REVIEW_HEAD_CHARS].rstrip()
    tail = long_text[-REVIEW_TAIL_CHARS:].lstrip()
    assert out.startswith(head) or (not head and out.startswith("[..."))
    assert out.rstrip().endswith(tail.rstrip()) or (not tail and "[..." in out)


def test_quick_heuristics_empty():
    score, problems, validation = _quick_heuristics("")
    assert score == 0
    assert "Пустой" in problems
    assert validation is None


def test_quick_heuristics_has_prologue_and_chapter():
    text = "Пролог. Тут что-то. Глава 1. Ещё текст. Глава 2. И ещё. Глава 3. Конец."
    score, problems, _ = _quick_heuristics(text, min_words=5)
    assert score >= 7
    assert "глава" in text.lower()


def test_quick_heuristics_no_chapter():
    text = "Какой-то текст без явной структуры. Конец."
    score, problems, _ = _quick_heuristics(text, min_words=5)
    assert "структур" in problems or score < 10


def test_quick_heuristics_meta_penalty():
    text = "Пролог. Глава 1. Текст. Вот несколько шагов, которые можно улучшить. Конец."
    score, problems, _ = _quick_heuristics(text, min_words=5)
    assert "мета-советы" in problems or "можно улучшить" in " ".join(problems).lower()
    assert score <= 8


def test_quick_heuristics_non_russian_penalty():
    text = "Пролог. Глава 1. Нормальный русский текст. Глава 2. 的陆元宝重正人他们季炸茉秀建. Ещё слова."
    score, problems, _ = _quick_heuristics(text, min_words=5)
    assert "локализация" in problems or "иероглиф" in problems
    assert score <= 7


@patch("qwen_skazki.review.review_draft_service.chat_generate_text")
def test_review_draft_valid_json_from_llm(mock_chat):
    mock_chat.return_value = '{"score": 8, "pass": true, "reasons": "ok", "feedback": "fix this"}'
    story = "Пролог. Глава 1. Текст. Глава 2. Ещё. Глава 3. Эпилог. " + " слово" * 500
    llm = MagicMock()
    r = review_draft(llm, story=story, age=9, tz_prompt="ТЗ", min_score=7, min_words=400)
    assert r.score == 8
    assert r.pass_ok is True
    assert "fix this" in r.feedback
    mock_chat.assert_called_once()


@patch("qwen_skazki.review.review_draft_service.chat_generate_text")
def test_review_draft_empty_llm_response(mock_chat):
    mock_chat.return_value = ""
    story = "Пролог. Глава 1. Текст. Глава 2. Глава 3. Эпилог. " + " слово" * 500
    llm = MagicMock()
    r = review_draft(llm, story=story, age=9, tz_prompt="ТЗ", min_score=7, min_words=400)
    assert r.word_count >= 400
    mock_chat.assert_called_once()


@patch("qwen_skazki.review.review_draft_service.chat_generate_text")
def test_review_draft_invalid_json_fallback_to_heuristics(mock_chat):
    mock_chat.return_value = "{ invalid json"
    story = "Пролог. Глава 1. Текст. Глава 2. Глава 3. Эпилог. " + " слово" * 500
    llm = MagicMock()
    r = review_draft(llm, story=story, age=9, tz_prompt="ТЗ", min_score=7, min_words=400)
    assert r.word_count >= 400
    mock_chat.assert_called_once()


@patch("qwen_skazki.review.review_draft_service.chat_generate_text")
def test_review_draft_pass_ok_false_when_reading_time_below_target(mock_chat):
    mock_chat.return_value = '{"score": 9, "pass": true, "reasons": "ok", "feedback": "ok"}'
    word_count_short = 5000
    story = "Пролог. Глава 1. " + (" слово" * word_count_short) + " Глава 2. Глава 3. Эпилог."
    llm = MagicMock()
    r = review_draft(
        llm,
        story=story,
        age=14,
        tz_prompt="ТЗ",
        min_score=7,
        min_words=1000,
        target_reading_minutes_min=85.0,
    )
    assert r.score == 9
    assert r.pass_ok is False
    assert r.word_count >= word_count_short
    assert r.reading_time_minutes < 85.0
