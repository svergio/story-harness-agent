from __future__ import annotations

import re
from pathlib import Path

import pytest

from story_harness.config import load_config, project_root
from story_harness.domain import StoryProject
from story_harness.skills import SkillLibrary, parse_frontmatter
from story_harness.tools import RunState, build_tools

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
EXPECTED = {
    "interview-brief",
    "cast-and-places",
    "location-design",
    "plot-plan",
    "story-write",
    "story-craft",
    "story-critic",
    "story-fixer",
    "story-review",
    "story-markdown",
    "story-memory",
    "illustration-lock",
}
FORBIDDEN = ("local-llm-agent", "second_brain", "BibLLMsteak", "~/.agents", "firecrawl")
EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F]")


def skill_files() -> list[Path]:
    return sorted(SKILLS.glob("*/SKILL.md"))


def test_list_skills_returns_only_repo_skills(tmp_path, monkeypatch, config):
    home = tmp_path / "home"
    decoy = home / ".agents" / "skills" / "decoy-skill"
    decoy.mkdir(parents=True)
    (decoy / "SKILL.md").write_text("---\nname: decoy-skill\ndescription: outside\n---\nnope\n", encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(tmp_path)

    library = SkillLibrary(project_root() / "skills")
    state = RunState(role="planner", config=config, project=StoryProject.under(tmp_path, "fox"), skills=library)
    (tool,), _ = build_tools(["list_skills"], state)
    names = {line.split("\t")[0] for line in tool.invoke({}).splitlines()}

    assert names == EXPECTED
    assert library.root == SKILLS.resolve()


@pytest.mark.parametrize("path", skill_files(), ids=lambda p: p.parent.name)
def test_skill_frontmatter_and_body(path):
    text = path.read_text(encoding="utf-8")
    meta, body = parse_frontmatter(text)
    assert meta.get("name") == path.parent.name
    assert 20 <= len(str(meta.get("description", ""))) <= 300
    assert body.strip().startswith("# ")
    assert len(text.splitlines()) <= 120
    assert not EMOJI.search(text)
    assert not any(word in text for word in FORBIDDEN)


def test_skill_folders_match_expected():
    assert {p.parent.name for p in skill_files()} == EXPECTED


def test_every_role_skill_exists_and_preloads_main_skill():
    config = load_config(ROOT / "config" / "story.example.yaml", env={}, root=ROOT)
    for name, role in config.roles.items():
        assert set(role.skills) <= EXPECTED, name
        assert role.preload and role.preload[0] == role.skills[0], name
    for name in ("writer", "fixer", "reviewer"):
        assert "story-markdown" in config.roles[name].preload
    for name in ("planner", "writer", "critic", "fixer", "reviewer"):
        assert "story-craft" in config.roles[name].preload
    assert "suggest_names" in config.roles["cast"].tools


def test_skill_reference_loads_by_name_only():
    library = SkillLibrary(SKILLS)
    assert "References (load_skill with ref): propp" in library.load("plot-plan")
    assert "absentation" in library.load("plot-plan", ref="propp")
    with pytest.raises(FileNotFoundError):
        library.load("plot-plan", ref="../../story-markdown/SKILL")


def test_story_craft_references_load():
    library = SkillLibrary(SKILLS)
    loaded = library.load("story-craft")
    assert "References (load_skill with ref): scene, slop" in loaded
    assert "yes, but" in library.load("story-craft", ref="scene")
    assert "palpable" in library.load("story-craft", ref="slop")
    assert "создавал атмосферу" in library.load("story-craft", ref="slop")


def test_interview_skill_and_prompt_do_not_default_a_child_brief():
    skill = (SKILLS / "interview-brief" / "SKILL.md").read_text(encoding="utf-8")
    prompt = (ROOT / "src" / "story_harness" / "prompts" / "interviewer.md").read_text(encoding="utf-8")
    blob = skill + prompt
    assert "integer 3-12" not in blob
    assert "Fill anything still missing with defaults: age 6" not in blob
    assert "Do not invent" in blob or "never invent" in blob.lower() or "Do not invent a children's brief" in prompt
    assert "rating" in skill and "genre" in skill and "cast_supporting" in skill


def test_notice_credits_adapted_sources():
    notice = (SKILLS / "NOTICE.md").read_text(encoding="utf-8")
    assert "github.com/obsidianmd/obsidian-skills" in notice
    assert "github.com/danjdewhurst/story-skills" in notice
    assert "MIT License" in notice
