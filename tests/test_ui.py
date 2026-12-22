from __future__ import annotations

import io
from typing import Any

import pytest
from rich.console import Console
from story_fake import StoryFake

from story_harness.chat import Command, parse_command, set_model
from story_harness.decisions import DecisionsClient
from story_harness.pipeline import Runtime, create_project, run_all
from story_harness.ui import HANDLERS, Renderer, banner, endpoint_host

EXTRA_EVENTS: list[dict[str, Any]] = [
    {"event": "gate_hint", "slug": "s", "stage": "plan_fixer", "choice": "skip", "confidence": 0.9, "reason": "minor"},
    {"event": "loop_back", "slug": "s", "gate": "draft", "to": "writer", "round": 2, "reasons": ["weak ending"]},
    {"event": "verdict", "slug": "s", "stage": "draft_review", "gate": "draft", "verdict": "fail", "score": None, "reasons": ["a", "b"], "round": 1, "max_rounds": 2},
    {"event": "landing", "slug": "s", "stage": "writer", "role": "writer", "step": 40, "max_steps": 40},
    {"event": "continue", "slug": "s", "stage": "writer", "role": "writer", "step": 3, "max_steps": 40},
    {"event": "adopt", "slug": "s", "stage": "writer", "role": "writer", "path": "chapters/chapter-01.md", "step": 3, "max_steps": 40},
    {"event": "image", "slug": "s", "stage": "images", "role": None, "kind": "sheet", "id": "alisa", "path": "character-sheets/alisa.png", "ok": True, "regenerated": True},
    {"event": "image", "slug": "s", "stage": "images", "role": None, "kind": "scene", "id": "ch1-1", "path": "illustrations/01.png", "ok": False, "error": "timeout"},
    {"event": "vision_mismatch", "slug": "s", "stage": "images", "role": None, "id": "alisa", "tokens": ["small red fox cub"]},
    {"event": "stage_error", "slug": "s", "stage": "writer", "role": "writer", "error": "writer failed: boom"},
    {"event": "something_new", "slug": "s", "detail": [1, 2]},
    {"event": "pipeline_end", "slug": "s", "status": "error", "stage": "writer", "reasons": ["writer failed: boom"]},
]


@pytest.fixture
def recorded(config, tmp_path) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    project = create_project(config, "короткая сказка про лису")
    runtime = Runtime(
        config=config,
        chat_factory=StoryFake().factory,
        services={"mcp_tools": ()},
        skills_root=tmp_path / "skills",
        decisions=DecisionsClient(None),
        on_event=events.append,
    )
    run_all(project, runtime)
    return [*events, {"event": "pipeline_start", "slug": "s", "phases": ["draft"]}, *EXTRA_EVENTS]


def test_recorded_events_cover_every_handler(recorded):
    assert set(HANDLERS) <= {event["event"] for event in recorded}


def test_live_renderer_handles_every_event(recorded):
    out = io.StringIO()
    console = Console(file=out, force_terminal=True, color_system="standard", width=110)
    renderer = Renderer(console, live=True)
    for event in recorded:
        renderer(event)
        console.print(renderer.render())
    renderer.close()

    text = out.getvalue()
    assert "\x1b[" in text and "[x]" in text and "steps" in text
    assert "write_file" in text
    assert "plan gate PASS" in text
    assert "content=" not in text and "old_text=" not in text
    renderer({"event": "pipeline_start", "slug": "s", "phases": ["plan"]})
    renderer({"event": "stage_start", "slug": "s", "stage": "interview", "role": "interviewer"})
    renderer({"event": "llm", "slug": "s", "stage": "interview", "role": "interviewer", "step": 0, "max_steps": 20})
    dumped = Console(file=io.StringIO(), force_terminal=True, width=110, color_system="standard")
    dumped.print(renderer.render())
    shown = dumped.file.getvalue()
    assert "steps" in shown and "interview" in shown and "thinking" in shown
    renderer.close()


def test_plain_renderer_writes_clean_lines(recorded):
    out = io.StringIO()
    renderer = Renderer(Console(file=out, force_terminal=False, width=80))
    assert not renderer.live_mode
    for event in recorded:
        renderer(event)
    renderer.close()

    text = out.getvalue()
    assert "\x1b[" not in text
    lines = text.splitlines()
    assert any(line.startswith("cast") and "start" in line for line in lines)
    assert any("write_file" in line and "path=bible/characters/alisa.md" in line for line in lines)
    assert "draft gate FAIL" in text and "loop back draft -> writer" in text
    assert "something_new" in text and "FAILED  timeout" in text


def test_ask_pauses_live_display_and_returns_answer():
    console = Console(file=io.StringIO(), force_terminal=True, width=80)
    renderer = Renderer(console, live=True)
    renderer({"event": "pipeline_start", "slug": "s", "phases": ["plan"]})
    renderer({"event": "stage_start", "slug": "s", "stage": "interview", "role": "interviewer"})
    assert renderer.ask("Сколько лет читателю?", lambda: "6") == "6"
    renderer.close()
    assert "Сколько лет читателю?" in console.file.getvalue()


def test_no_color_keeps_the_renderer_plain(monkeypatch, recorded):
    monkeypatch.setenv("NO_COLOR", "1")
    out = io.StringIO()
    renderer = Renderer(Console(file=out, force_terminal=True, width=80, no_color=True))
    assert not renderer.live_mode
    for event in recorded:
        renderer(event)
    renderer.close()
    assert "\x1b[" not in out.getvalue()


def test_banner_shows_host_only(config):
    runtime = config.runtime.model_copy(update={"llm_base_url": "https://user:hunter2@llm.example.org:8443/v1", "llm_api_key": "sk-secret"})
    out = io.StringIO()
    Console(file=out, width=100).print(banner(config.model_copy(update={"runtime": runtime})))
    text = out.getvalue()
    assert "llm.example.org:8443" in text and "qwen4-35b-iq2" in text
    assert "hunter2" not in text and "sk-secret" not in text and "/v1" not in text
    assert endpoint_host(None) == "not set"


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("/model writer qwen4-coder", ("model", ["writer", "qwen4-coder"])),
        ("/model", ("model", [])),
        ("/export korotkaya-skazka pdf", ("export", ["korotkaya-skazka", "pdf"])),
        ("/export", ("export", [])),
        ("/help", ("help", [])),
        ("/EXIT", ("quit", [])),
        ("сказка про лису", ("new", ["сказка", "про", "лису"])),
        ("/plan сказка про ежа", ("plan", ["сказка", "про", "ежа"])),
    ],
)
def test_parse_command(line, expected):
    command = parse_command(line)
    assert (command.name, command.args) == expected


def test_parse_command_keeps_the_idea_whole_and_ignores_blank_lines():
    assert parse_command("/new  лиса и ёж ") == Command("new", "лиса и ёж")
    assert parse_command("   ") is None


def test_set_model_overrides_a_role_or_slot_from_available(config):
    updated = set_model(config, "writer", "qwen4-coder")
    assert updated.model_for("writer") == "qwen4-coder" and updated.model_for("planner") == "inkling-2-mini"
    assert set_model(config, "image", "sdxl-anime").models.image == "sdxl-anime"
    with pytest.raises(ValueError, match="available"):
        set_model(config, "writer", "gpt-nope")
    with pytest.raises(ValueError, match="unknown role or slot"):
        set_model(config, "narrator", "qwen4-coder")
