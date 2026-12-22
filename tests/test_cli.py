from pathlib import Path

import pytest
from story_fake import StoryFake

from story_harness import bible
from story_harness.cli import main
from story_harness.config import load_config

ROOT = Path(__file__).resolve().parents[1]


def test_help_exits_zero(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    assert "--plan" in capsys.readouterr().out


@pytest.mark.parametrize("argv", [[], ["--plan", "лиса"], ["--run", "fox"], ["--auto", "лиса"]])
def test_modes_are_placeholders(argv, capsys):
    assert main(argv) == 0
    assert "not implemented yet" in capsys.readouterr().out


@pytest.fixture
def clean_clone(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    example = (ROOT / "config" / "story.example.yaml").read_text(encoding="utf-8")
    (tmp_path / "config" / "story.yaml").write_text(example.replace("backend: st", "backend: none"), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    for key in ("LLM_BASE_URL", "STORIES_DIR", "STORY_RAG_DB", "AGENT_SESSIONS_DB"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("DECISIONS_ENABLED", "0")
    return tmp_path


def test_print_runs_the_whole_pipeline_with_a_fake_llm(clean_clone, capsys):
    assert main(["--print", "короткая сказка про лису"], chat_factory=StoryFake().factory) == 0

    out = capsys.readouterr().out
    assert out.index("plan_review") < out.index("writer") and "story written" in out
    config = load_config(env={}, root=clean_clone)
    project = next(iter(config.runtime.stories_dir.iterdir()))
    story = (project / "story.md").read_text(encoding="utf-8")
    assert story.startswith("# ") and "## Глава 1." in story
    names = [bible.parse_character(p.read_text(encoding="utf-8")).name for p in (project / "bible" / "characters").glob("*.md")]
    assert names and all(name in story for name in names)


def test_print_without_endpoint_fails_cleanly(clean_clone, capsys):
    assert main(["--print", "лиса"]) == 2
    assert "LLM_BASE_URL" in capsys.readouterr().out
    assert not (clean_clone / "stories").exists()
