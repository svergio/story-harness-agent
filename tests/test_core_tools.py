from __future__ import annotations

import json

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import StructuredTool
from pydantic import ValidationError

from story_harness.config import RoleConfig
from story_harness.llm import make_chat, message_text
from story_harness.long_read import FoldStore
from story_harness.plan_board import PlanBoard
from story_harness.session import SessionLog
from story_harness.skills import SkillLibrary
from story_harness.thinking import ThinkingSession
from story_harness.tools import TOOL_FACTORIES, RunState, build_tools, wrap


def write_skill(folder, name, body="body"):
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {name} desc\n---\n{body}\n", encoding="utf-8")


def test_skills_loader_ignores_dirs_outside_repo_skills(tmp_path):
    repo = tmp_path / "repo"
    write_skill(repo / "skills" / "story-markdown", "story-markdown", "Headings first.")
    write_skill(repo / "other" / "parent-skill", "parent-skill")
    write_skill(tmp_path / "outside" / "evil", "evil")
    (repo / "skills" / "evil").symlink_to(tmp_path / "outside" / "evil", target_is_directory=True)
    library = SkillLibrary(repo / "skills")

    assert [s.name for s in library.list()] == ["story-markdown"]
    assert "Headings first." in library.load("story-markdown")
    for name in ("evil", "parent-skill", "../outside/evil"):
        with pytest.raises(FileNotFoundError):
            library.load(name)


def test_skills_allowlist_and_preload(tmp_path):
    write_skill(tmp_path / "story-markdown", "story-markdown", "MD rules.")
    write_skill(tmp_path / "story-critic", "story-critic", "Critic rules.")
    library = SkillLibrary(tmp_path, allow=["story-markdown", "missing-yet"])

    assert [s.name for s in library.list()] == ["story-markdown"]
    with pytest.raises(FileNotFoundError):
        library.load("story-critic")
    assert "MD rules." in library.preload_block(["story-markdown", "missing-yet"])
    assert "story-critic" not in library.catalog_block()


def test_role_preload_must_be_in_allowlist():
    with pytest.raises(ValidationError):
        RoleConfig(skills=["a"], preload=["b"], max_steps=1, max_tokens=1, timeout_sec=1, model_role="tools")


def test_plan_board_round_trip_and_idempotent(tmp_path):
    path = tmp_path / "plan.json"
    board = PlanBoard(path)
    first = board.add("Придумать героев")
    board.add("Наметить локации")
    assert board.add("придумать героев") == first
    board.update(first.id, status="done")
    before = path.stat().st_mtime_ns
    board.update(first.id, status="done")
    assert path.stat().st_mtime_ns == before

    reloaded = PlanBoard(path).items()
    assert [(i.id, i.status) for i in reloaded] == [("p1", "done"), ("p2", "pending")]
    assert "- [done] p1: Придумать героев" in PlanBoard(path).view()
    with pytest.raises(ValueError):
        board.update("p2", status="later")
    with pytest.raises(KeyError):
        board.update("p9", status="done")


def test_fold_and_recall_slice():
    store = FoldStore(budget_chars=100)
    assert store.fold("short") == "short"
    text = "".join(str(i % 10) for i in range(500))
    stub = store.fold(text, "read_file")
    handle = stub.split("#", 1)[1].split()[0]
    assert stub.startswith("[folded #") and "chars=500" in stub
    assert store.recall(handle, offset=120, limit=30).startswith(text[120:150])
    assert store.recall(handle, offset=480, limit=50) == text[480:]
    with pytest.raises(KeyError):
        store.recall("nope")


def test_session_append_and_load_filters_role(tmp_path):
    log = SessionLog(tmp_path / "s" / "session.jsonl")
    call = AIMessage(content="", tool_calls=[{"id": "x", "name": "read_file", "args": {"path": "a"}}])
    log.append("writer", [HumanMessage(content="w1"), call, ToolMessage(content="r", tool_call_id="x")])
    log.append("critic", [HumanMessage(content="c1"), AIMessage(content="c-ans")])
    log.append("writer", [HumanMessage(content="w2"), AIMessage(content="w-ans")])

    writer = log.load("writer")
    assert [m.content for m in writer] == ["w1", "", "r", "w2", "w-ans"]
    assert writer[1].tool_calls[0]["name"] == "read_file"
    assert [m.content for m in log.load("writer", max_chars=3)] == ["w2", "w-ans"]


def test_thinking_session_tracks_branches():
    session = ThinkingSession()
    session.process(thought="a", nextThoughtNeeded=True, thoughtNumber=1, totalThoughts=1)
    out = json.loads(session.process(thought="b", nextThoughtNeeded=False, thoughtNumber=2, totalThoughts=1, branchFromThought=1, branchId="alt"))
    assert out == {"thoughtNumber": 2, "totalThoughts": 2, "nextThoughtNeeded": False, "branches": ["alt"], "thoughtHistoryLength": 2}
    with pytest.raises(ValueError):
        session.process(thought=" ", nextThoughtNeeded=False, thoughtNumber=3, totalThoughts=3)


def test_edit_file_replaces_one_exact_span(config, project, tmp_path):
    project.root.mkdir(parents=True)
    project.draft.write_text("Лиса отдала Совe ягоды.\nСова кивнула.\n", encoding="utf-8")
    state = RunState(
        role="fixer",
        config=config,
        project=project,
        skills=SkillLibrary(tmp_path),
        allowed_writes=frozenset({"draft.md"}),
    )
    tools, skipped = build_tools(["edit_file"], state)
    assert skipped == []
    edit = tools[0]

    assert edit.invoke({"path": "draft.md", "old_text": "Совe", "new_text": "Сове"}).startswith("edited draft.md")
    assert project.draft.read_text(encoding="utf-8") == "Лиса отдала Сове ягоды.\nСова кивнула.\n"
    assert state.written == ["draft.md"]

    missing = edit.invoke({"path": "draft.md", "old_text": "нет такой фразы", "new_text": "x"})
    assert missing.startswith("TOOL_ERROR") and "not found" in missing
    denied = edit.invoke({"path": "plot.md", "old_text": "a", "new_text": "b"})
    assert denied.startswith("TOOL_ERROR") and "refused" in denied


def test_check_diff_and_todo_see_this_run(config, project, tmp_path):
    project.root.mkdir(parents=True)
    project.draft.write_text("Лиса отдала Совe ягоды.\n", encoding="utf-8")
    state = RunState(
        role="fixer",
        config=config,
        project=project,
        skills=SkillLibrary(tmp_path),
        allowed_writes=frozenset({"draft.md"}),
        baselines={"draft.md": "Лиса отдала Совe ягоды.\n"},
    )
    tools, skipped = build_tools(["edit_file", "check_diff", "todo"], state)
    assert skipped == []
    by_name = {tool.name: tool for tool in tools}
    by_name["edit_file"].invoke({"path": "draft.md", "old_text": "Совe", "new_text": "Сове"})
    diff = by_name["check_diff"].invoke({"path": "draft.md"})
    assert "-Лиса отдала Совe ягоды." in diff and "+Лиса отдала Сове ягоды." in diff
    assert "draft.md: 4 words" in diff
    board = by_name["todo"].invoke({"action": "add", "title": "поправить имя Совы"})
    assert "поправить имя Совы" in board


def test_wrap_returns_tool_error():
    def boom() -> str:
        raise RuntimeError("bad")

    assert wrap(boom)() == "TOOL_ERROR: RuntimeError: bad"


def test_build_tools_skips_unknown_and_accepts_registered(monkeypatch, config, project, tmp_path):
    state = RunState(role="writer", config=config, project=project, skills=SkillLibrary(tmp_path))
    lookup = StructuredTool.from_function(func=lambda query: f"hit:{query}", name="web_lookup", description="search")
    tools, skipped = build_tools(["read_file", "web_lookup", "ask_user", "mcp__search"], state)
    assert [t.name for t in tools] == ["read_file"]
    assert skipped == ["web_lookup", "ask_user", "mcp__search"]

    monkeypatch.setitem(TOOL_FACTORIES, "web_lookup", lambda s: lookup)
    monkeypatch.setitem(TOOL_FACTORIES, "mcp__search", lambda s: [lookup])
    state.ask_user = lambda q: "семь лет"
    tools, skipped = build_tools(["web_lookup", "ask_user", "mcp__search"], state)
    assert [t.name for t in tools] == ["web_lookup", "ask_user"]
    assert skipped == []
    assert tools[1].invoke({"question": "Возраст?"}) == "семь лет"


def test_make_chat_reads_env(monkeypatch):
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    with pytest.raises(RuntimeError):
        make_chat("inkling-2-mini")
    monkeypatch.setenv("LLM_BASE_URL", "http://example.invalid/v1")
    monkeypatch.setenv("LLM_API_KEY", "k")
    chat = make_chat("inkling-2-mini", max_tokens=10)
    assert chat.openai_api_base == "http://example.invalid/v1"
    assert chat.model_name == "inkling-2-mini"
    assert message_text(AIMessage(content="<think>x</think> hi")) == "hi"
