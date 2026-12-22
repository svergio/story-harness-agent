from __future__ import annotations

from datetime import datetime, timedelta, timezone

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from story_harness.archive import SessionArchive, message_turns, utc_ts
from story_harness.skills import SkillLibrary
from story_harness.tools import RunState, build_tools


def test_session_search_finds_turn_and_filters_story(tmp_path):
    archive = SessionArchive(tmp_path / "sessions.db")
    archive.add("lisa-tale", "writer", "r1", [("task", "Напиши главу про золотой ключ"), ("assistant", "Алиса нашла ключ под дубом.")])
    archive.add("bear-tale", "writer", "r2", [("assistant", "Медведь нашёл ключ в берлоге.")])

    hits = archive.search("ключ")
    assert {h["story_id"] for h in hits} == {"lisa-tale", "bear-tale"}
    scoped = archive.search("ключ", story_id="bear-tale")
    assert [h["story_id"] for h in scoped] == ["bear-tale"]
    assert "[ключ]" in scoped[0]["snippet"]
    assert archive.search("дубом", story_id="lisa-tale")[0]["kind"] == "assistant"
    assert archive.search("   ") == []


def test_archive_dedups_and_prunes_old_rows(tmp_path):
    archive = SessionArchive(tmp_path / "sessions.db", retention_days=90)
    old = utc_ts(datetime.now(timezone.utc) - timedelta(days=91))
    archive.add("lisa-tale", "critic", "old", [("assistant", "Старая заметка про лису.")], ts=old)
    assert archive.search("заметка") == []

    assert archive.add("lisa-tale", "critic", "r1", [("assistant", "Свежая заметка про лису.")]) == 1
    assert archive.add("lisa-tale", "critic", "r1", [("assistant", "Свежая заметка про лису.")]) == 0
    assert len(archive.search("заметка")) == 1
    assert archive.prune(days=0, now=datetime.now(timezone.utc) + timedelta(days=1)) == 1
    assert archive.search("заметка") == []


def test_message_turns_caps_and_tool_calls():
    call = AIMessage(content="", tool_calls=[{"id": "1", "name": "story_rag", "args": {"query": "ключ"}}])
    turns = message_turns([HumanMessage(content="задача"), call, ToolMessage(content="x" * 2000, tool_call_id="1")])
    assert turns[0] == ("task", "задача")
    assert turns[1][0] == "assistant" and "story_rag" in turns[1][1]
    assert turns[2] == ("tool", "x" * 600)


def test_session_search_tool(config, project, tmp_path):
    archive = SessionArchive(tmp_path / "sessions.db")
    archive.add("lisa-tale", "writer", "r1", [("assistant", "Алиса подружилась с ежом.")])
    state = RunState(role="writer", config=config, project=project, skills=SkillLibrary(tmp_path), services={"archive": archive})
    tools, skipped = build_tools(["session_search"], state)
    assert not skipped
    assert "lisa-tale/writer assistant" in tools[0].invoke({"query": "ежом", "story_id": "lisa-tale"})
    assert tools[0].invoke({"query": "ежом", "story_id": "other"}) == "(no matches)"
