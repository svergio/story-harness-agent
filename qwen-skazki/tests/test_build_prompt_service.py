import pytest

from qwen_skazki.prompting.build_prompt_service import (
    build_prompt_spec_from_theme,
    build_system_prompt,
    build_user_prompt,
)


def test_build_system_prompt_age_9():
    s = build_system_prompt(9)
    assert "9" in s
    assert "аудитория" in s.lower() or "ребёнок" in s.lower()
    assert "по-русски" in s.lower() or "русски" in s


def test_build_system_prompt_age_14():
    s = build_system_prompt(14)
    assert "14" in s
    assert build_system_prompt(9) != build_system_prompt(14)


def test_build_user_prompt_empty_theme():
    s = build_user_prompt("")
    assert "волшебная долина" in s or "долина" in s


def test_build_user_prompt_theme_present():
    s = build_user_prompt("космические коты")
    assert "космические коты" in s


def test_build_prompt_spec_from_theme():
    spec = build_prompt_spec_from_theme("тема", 10)
    assert spec.system_prompt
    assert spec.user_prompt
    assert "10" in spec.system_prompt
    assert "тема" in spec.user_prompt


def test_build_prompt_spec_different_ages():
    a9 = build_prompt_spec_from_theme("х", 9)
    a14 = build_prompt_spec_from_theme("х", 14)
    assert a9.system_prompt != a14.system_prompt
