from unittest.mock import patch

import pytest

from qwen_skazki.generation.generate_by_tz_service import (
    _truncate_for_revise,
    REVISE_HEAD_CHARS,
    REVISE_MAX_CHARS,
    REVISE_TAIL_CHARS,
)
from qwen_skazki.utils.text_utils import strip_meta_tail


@patch("qwen_skazki.utils.text_utils.get_progress_log", return_value=None)
def test_strip_meta_tail_plain(mock_log):
    text = "Пролог. Глава 1. Конец сказки."
    assert strip_meta_tail(text) == text


@patch("qwen_skazki.utils.text_utils.get_progress_log", return_value=None)
def test_strip_meta_tail_removes_review_block(mock_log):
    story = (
        "Название. Пролог. Глава 1. Жили-были.\n\n"
        "Это написанная сказка для детей. Вот несколько шагов, которые можно улучшить:\n"
        "1. Построение исторических событий. 2. Глубокий финал."
    )
    out = strip_meta_tail(story)
    assert "Вот несколько шагов" not in out
    assert "можно улучшить" not in out
    assert out.rstrip().endswith("Жили-были.")


def test_truncate_for_revise_short():
    short = "x" * (REVISE_MAX_CHARS - 1)
    assert _truncate_for_revise(short) == short


def test_truncate_for_revise_long():
    long_text = "б " * (REVISE_MAX_CHARS // 2 + 500)
    out = _truncate_for_revise(long_text)
    assert len(out) < len(long_text)
    assert "[... опущено середина" in out
    head = long_text[:REVISE_HEAD_CHARS].rstrip()
    tail = long_text[-REVISE_TAIL_CHARS:].lstrip()
    assert out.startswith(head) or (not head and out.startswith("[..."))
    assert out.rstrip().endswith(tail.rstrip()) or (not tail and "[..." in out)
