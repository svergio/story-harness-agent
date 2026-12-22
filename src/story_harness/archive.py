from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterable, Mapping
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.tools import BaseTool

from story_harness.config import StoryConfig
from story_harness.llm import message_text
from story_harness.textutil import fts_query
from story_harness.tools import RunState, make_tool, register_tool

log = logging.getLogger(__name__)

RETENTION_DAYS = 90
TS_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
TEXT_CAPS = {"task": 1500, "assistant": 4000, "tool": 600}
SCHEMA = """
CREATE TABLE IF NOT EXISTS turns(
    id INTEGER PRIMARY KEY,
    story_id TEXT NOT NULL,
    role TEXT NOT NULL,
    run_id TEXT NOT NULL,
    ts TEXT NOT NULL,
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    UNIQUE(story_id, role, run_id, kind, text)
);
CREATE INDEX IF NOT EXISTS turns_ts ON turns(ts);
CREATE INDEX IF NOT EXISTS turns_story ON turns(story_id);
"""
FTS = """
CREATE VIRTUAL TABLE IF NOT EXISTS {name} USING fts5(text, content='turns', content_rowid='id', tokenize='{tokenizer}');
CREATE TRIGGER IF NOT EXISTS {name}_ai AFTER INSERT ON turns BEGIN
    INSERT INTO {name}(rowid, text) VALUES (new.id, new.text);
END;
CREATE TRIGGER IF NOT EXISTS {name}_ad AFTER DELETE ON turns BEGIN
    INSERT INTO {name}({name}, rowid, text) VALUES ('delete', old.id, old.text);
END;
"""


def utc_ts(moment: datetime | None = None) -> str:
    return (moment or datetime.now(timezone.utc)).strftime(TS_FORMAT)


def message_turns(messages: Iterable[BaseMessage]) -> list[tuple[str, str]]:
    turns = []
    for message in messages:
        if isinstance(message, HumanMessage):
            kind = "task"
        elif isinstance(message, AIMessage):
            kind = "assistant"
        elif isinstance(message, ToolMessage):
            kind = "tool"
        else:
            continue
        text = message_text(message)
        calls = getattr(message, "tool_calls", None) or []
        if calls:
            text += "\n" + "\n".join(f"{call['name']}({call.get('args') or {}})" for call in calls)
        text = text.strip()[: TEXT_CAPS[kind]]
        if text:
            turns.append((kind, text))
    return turns


class SessionArchive:
    def __init__(self, path: Path, retention_days: int = RETENTION_DAYS) -> None:
        self.path = Path(path)
        self.retention_days = retention_days
        self.trigram = False
        self._ready = False

    def connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.path), timeout=30)
        conn.row_factory = sqlite3.Row
        if not self._ready:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA + FTS.format(name="turns_fts", tokenizer="unicode61 remove_diacritics 2"))
            try:
                conn.executescript(FTS.format(name="turns_tri", tokenizer="trigram"))
                self.trigram = True
            except sqlite3.OperationalError:
                log.warning("sqlite has no trigram tokenizer; session_search uses word matching only")
            self._ready = True
        return conn

    def add(self, story_id: str, role: str, run_id: str, turns: Iterable[tuple[str, str]], ts: str | None = None) -> int:
        stamp = ts or utc_ts()
        rows = [(story_id, role, run_id or stamp, stamp, kind, text) for kind, text in turns]
        if not rows:
            return 0
        with closing(self.connect()) as conn, conn:
            added = conn.executemany(
                "INSERT OR IGNORE INTO turns(story_id, role, run_id, ts, kind, text) VALUES (?, ?, ?, ?, ?, ?)", rows
            ).rowcount
        self.prune()
        return added

    def prune(self, days: int | None = None, now: datetime | None = None) -> int:
        cutoff = utc_ts((now or datetime.now(timezone.utc)) - timedelta(days=self.retention_days if days is None else days))
        with closing(self.connect()) as conn, conn:
            return conn.execute("DELETE FROM turns WHERE ts < ?", (cutoff,)).rowcount

    def search(self, query: str, story_id: str | None = None, limit: int = 5) -> list[dict[str, Any]]:
        q = (query or "").strip()
        limit = max(1, min(int(limit or 5), 50))
        if not q:
            return []
        with closing(self.connect()) as conn:
            queries = []
            if self.trigram and len(q) >= 3:
                queries.append(("turns_tri", '"' + q.replace('"', '""') + '"', 64))
            if words := fts_query(q):
                queries.append(("turns_fts", words, 24))
            scope, params = ("AND t.story_id = ?", [story_id]) if story_id else ("", [])
            hits: dict[int, dict[str, Any]] = {}
            for table, match, tokens in queries:
                rows = conn.execute(
                    f"SELECT t.id, t.story_id, t.role, t.run_id, t.ts, t.kind, "
                    f"snippet({table}, 0, '[', ']', '...', {tokens}) AS snippet "
                    f"FROM {table} JOIN turns t ON t.id = {table}.rowid "
                    f"WHERE {table} MATCH ? {scope} ORDER BY bm25({table}) LIMIT ?",
                    [match, *params, limit],
                )
                for row in rows:
                    hits.setdefault(row["id"], dict(row))
                if len(hits) >= limit:
                    break
        return list(hits.values())[:limit]


def archive_for(config: StoryConfig, services: Mapping[str, Any]) -> SessionArchive:
    return services.get("archive") or SessionArchive(config.runtime.agent_sessions_db)


def archive_run(
    config: StoryConfig,
    services: Mapping[str, Any],
    story_id: str,
    role: str,
    run_id: str,
    messages: Iterable[BaseMessage],
) -> int:
    try:
        return archive_for(config, services).add(story_id, role, run_id, message_turns(messages))
    except Exception as exc:  # noqa: BLE001
        log.warning("session archive skipped: %s", exc)
        return 0


def format_hits(hits: list[dict[str, Any]]) -> str:
    return "\n".join(f"[{h['ts']}] {h['story_id']}/{h['role']} {h['kind']}: {h['snippet']}" for h in hits) or "(no matches)"


@register_tool("session_search")
def _session_search(state: RunState) -> BaseTool:
    archive = archive_for(state.config, state.services)

    def session_search(query: str, story_id: str | None = None, limit: int = 5) -> str:
        return format_hits(archive.search(query, story_id, limit))

    return make_tool(
        "session_search",
        "Search past agent runs (tasks, answers, tool results) from the last 90 days. "
        "Pass story_id to limit hits to one story; omit it to search every story.",
        session_search,
    )
