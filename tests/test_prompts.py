from __future__ import annotations

import re
from importlib import resources

import pytest

ROLES = ("interviewer", "cast", "locator", "planner", "critic", "fixer", "reviewer", "writer", "illustrator")


def prompt(role: str) -> str:
    return (resources.files("story_harness") / "prompts" / f"{role}.md").read_text(encoding="utf-8")


def test_every_configured_role_has_a_prompt(config):
    assert set(config.roles) == set(ROLES)
    for role in ROLES:
        assert prompt(role).startswith(f"You are the {role} agent")


@pytest.mark.parametrize("role", ROLES)
def test_prompt_names_what_it_reads_and_writes(role):
    text = prompt(role)
    assert "- Read:" in text and "- Write:" in text
    assert not re.search(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", text)


def test_only_interviewer_mentions_ask_user():
    assert [role for role in ROLES if "ask_user" in prompt(role)] == ["interviewer"]


def test_role_boundaries_are_stated():
    assert "never rewrite" in prompt("critic")
    assert "only the files the critic named" in prompt("fixer") and "Never invent plot" in prompt("fixer")
    assert "Write: nothing" in prompt("reviewer") and '"verdict"' in prompt("reviewer")
    assert "exactly one chapter per run" in prompt("writer")
