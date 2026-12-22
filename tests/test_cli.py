from pathlib import Path

import pytest
from story_fake import INCOMPLETE_BRIEF, StoryFake

from story_harness import bible
from story_harness.cli import main
from story_harness.config import load_config

ROOT = Path(__file__).resolve().parents[1]
SEED = "короткая сказка про лису"


def test_help_exits_zero(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "--plan" in out and "--export" in out


@pytest.fixture
def clean_clone(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    example = (ROOT / "config" / "story.example.yaml").read_text(encoding="utf-8")
    (tmp_path / "config" / "story.yaml").write_text(example.replace("backend: st", "backend: none"), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    for key in ("LLM_BASE_URL", "LLM_API_KEY", "STORIES_DIR", "STORY_RAG_DB", "AGENT_SESSIONS_DB"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("DECISIONS_ENABLED", "0")
    return tmp_path


def only_story(root: Path) -> Path:
    return next(iter(load_config(env={}, root=root).runtime.stories_dir.iterdir()))


def test_print_runs_the_whole_pipeline_with_a_fake_llm(clean_clone, capsys):
    assert main(["--print", SEED], chat_factory=StoryFake().factory) == 0

    out = capsys.readouterr().out
    assert "\x1b[" not in out
    assert out.index("plan_review") < out.index("writer") and "story written" in out
    assert "plan gate PASS  score 8" in out and "loop back" not in out
    project = only_story(clean_clone)
    story = (project / "story.md").read_text(encoding="utf-8")
    assert story.startswith("# ") and "## Глава 1." in story
    names = [bible.parse_character(p.read_text(encoding="utf-8")).name for p in (project / "bible" / "characters").glob("*.md")]
    assert names and all(name in story for name in names)


@pytest.mark.parametrize("argv", [["--print", "лиса"], ["--plan", "лиса"], ["--auto", "лиса"]])
def test_running_modes_without_endpoint_fail_cleanly(clean_clone, capsys, argv):
    assert main(argv) == 2
    assert "LLM_BASE_URL is not set" in capsys.readouterr().out
    assert not (clean_clone / "stories").exists()


def test_run_unknown_slug_fails(clean_clone, capsys):
    assert main(["--run", "no-such-tale"]) == 1
    assert "no story 'no-such-tale'" in capsys.readouterr().out


def test_plan_then_run_with_pdf_export(clean_clone, capsys):
    pytest.importorskip("xhtml2pdf")
    asked: list[str] = []
    assert main(["--plan", SEED], chat_factory=StoryFake().factory, read=lambda prompt: asked.append(prompt) or "6") == 0
    project = only_story(clean_clone)
    assert (project / "plot.md").is_file() and not (project / "story.md").exists()
    assert f"story --run {project.name}" in capsys.readouterr().out

    assert main(["--run", project.name, "--export", "pdf"], chat_factory=StoryFake().factory) == 0
    out = capsys.readouterr().out
    assert (project / "story.md").is_file() and (project / "story.pdf").is_file()
    assert "exported:" in out

    (project / "story.pdf").unlink()
    assert main(["--run", project.name, "--export", "pdf"]) == 0
    assert (project / "story.pdf").is_file()


def test_print_interviews_when_a_reader_is_provided(clean_clone):
    fake = StoryFake(ask_on_interview=True)
    asked: list[str] = []
    assert main(["--print", SEED], chat_factory=fake.factory, read=lambda prompt: asked.append(prompt) or "0+") == 0
    interviewer = fake.calls[0]
    assert "ask_user" in interviewer.tools
    assert asked


def test_print_without_reader_exits_when_brief_fields_are_missing(clean_clone, capsys, monkeypatch):
    monkeypatch.setattr("story_harness.cli.sys.stdin.isatty", lambda: False)
    fake = StoryFake(brief=INCOMPLETE_BRIEF)
    assert main(["--print", "лиса"], chat_factory=fake.factory) == 1
    assert "brief.md is missing" in capsys.readouterr().out


def test_auto_tells_the_interviewer_to_ask_only_for_missing_fields(clean_clone):
    fake = StoryFake()
    assert main(["--auto", SEED], chat_factory=fake.factory, read=lambda prompt: "") == 0
    interviewer = fake.calls[0]
    assert "ask_user" in interviewer.tools and "Auto run" in interviewer.task


def test_interactive_chat_runs_slash_commands(clean_clone, capsys):
    script = iter(
        [
            "/help",
            "/model writer qwen4-coder",
            "/model writer not-a-model",
            "/model writer",
            "/stories",
            SEED,
            "/status",
            "/export md",
            "/skill",
            "/mcp",
            "/bogus",
            "/quit",
            "never read",
        ]
    )
    fake = StoryFake()
    assert main([], chat_factory=fake.factory, read=lambda prompt: next(script)) == 0

    out = capsys.readouterr().out
    assert "\x1b[" not in out
    assert "/export [slug] [pdf|md]" in out
    assert "writer -> qwen4-coder" in out and "is not listed under available" in out
    assert "no stories yet" in out
    assert "story written" in out and "exported:" in out
    assert "unknown command /bogus" in out and "no MCP servers" in out
    assert "qwen4-coder" in fake.models
    assert next(script) == "never read"
