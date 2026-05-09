from unittest.mock import patch

import pytest

from qwen_skazki.utils.text_utils import extract_json_block, strip_meta_tail, truncate_text


def test_extract_json_block_empty():
    assert extract_json_block("") is None
    assert extract_json_block("   ") is None


def test_extract_json_block_no_braces():
    assert extract_json_block("no json here") is None


def test_extract_json_block_single_object():
    assert extract_json_block('text {"a": 1} tail') == '{"a": 1}'


def test_extract_json_block_nested_braces():
    s = 'x {"a": {"b": 2}} y'
    assert extract_json_block(s) == '{"a": {"b": 2}}'


def test_extract_json_block_two_objects_returns_brace_block():
    s = ' {"first": 1} and {"second": 2} '
    out = extract_json_block(s)
    assert out is not None
    assert out.strip().startswith("{")
    assert "}" in out


@patch("qwen_skazki.utils.text_utils.get_progress_log", return_value=None)
def test_strip_meta_tail_plain(mock_log):
    text = "Пролог. Глава 1. Конец."
    assert strip_meta_tail(text) == text


@patch("qwen_skazki.utils.text_utils.get_progress_log", return_value=None)
def test_strip_meta_tail_removes_think_block(mock_log):
    text = "Начало. <think>reasoning</think> Конец."
    out = strip_meta_tail(text)
    assert "<think>" not in out and "reasoning" not in out
    assert "Начало" in out and "Конец" in out


@patch("qwen_skazki.utils.text_utils.get_progress_log", return_value=None)
def test_strip_meta_tail_removes_open_think(mock_log):
    text = "Начало. <think>unclosed"
    out = strip_meta_tail(text)
    assert "<think>" not in out
    assert "Начало" in out


@patch("qwen_skazki.utils.text_utils.get_progress_log", return_value=None)
def test_strip_meta_tail_removes_meta_tail_pattern(mock_log):
    text = "Сказка. Жили-были.\n\nЭто написанная сказка для детей. Вот шаги."
    out = strip_meta_tail(text)
    assert "Это написанная сказка" not in out
    assert out.rstrip().endswith("Жили-были.")


def test_truncate_text_short():
    short = "x" * 100
    assert truncate_text(short, max_chars=200) == short


def test_truncate_text_long():
    long_text = "a" * 500
    out = truncate_text(long_text, max_chars=100, head_chars=40, tail_chars=40)
    assert len(out) < len(long_text)
    assert "[... опущено ...]" in out
    assert out.startswith("a" * 40)
    assert out.endswith("a" * 40)


def test_truncate_text_custom_omit_label():
    long_text = "b" * 300
    out = truncate_text(long_text, max_chars=50, head_chars=20, tail_chars=20, omit_label="[cut]")
    assert "[cut]" in out
