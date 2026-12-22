from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from langchain_core.tools import BaseTool

from story_harness.domain import StoryProject
from story_harness.tools import RunState, make_tool, register_tool

LIMITS = {"memory": 2200, "user": 1400}
FILES = {"memory": "MEMORY.md", "user": "USER.md"}
TITLES = {"memory": "Story memory (continuity facts across runs)", "user": "Reader preferences"}
SEP = "\n§\n"
DESCRIPTION = (
    "Persistent story notes that survive across runs. target=memory holds continuity facts "
    "(names, promises, who knows what, visual-lock tokens); target=user holds reader preferences. "
    "action=add needs content; replace needs old_text (a substring of exactly one entry) and content; "
    "remove needs old_text. Keep entries short and replace stale ones."
)


def _parse(text: str) -> list[str]:
    entries, current = [], []
    for line in text.splitlines():
        if line.strip() == "§":
            entries.append("\n".join(current).strip())
            current = []
        else:
            current.append(line)
    entries.append("\n".join(current).strip())
    return [entry for entry in entries if entry]


def _usage(entries: list[str]) -> int:
    return len(SEP.join(entries))


def _check_target(target: str) -> str:
    target = (target or "memory").strip().lower()
    if target not in LIMITS:
        raise ValueError("target must be memory or user")
    return target


class MemoryStore:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def path(self, target: str) -> Path:
        return self.root / FILES[_check_target(target)]

    def entries(self, target: str) -> list[str]:
        path = self.path(target)
        return _parse(path.read_text(encoding="utf-8", errors="replace")) if path.is_file() else []

    def gauge(self, target: str, entries: list[str] | None = None) -> str:
        used = _usage(self.entries(target) if entries is None else entries)
        limit = LIMITS[target]
        return f"{target.upper()}: {used}/{limit} ({used * 100 // limit}%)"

    def _write(self, target: str, entries: list[str]) -> None:
        path = self.path(target)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(SEP.join(entries) + "\n" if entries else "", encoding="utf-8")
        os.replace(tmp, path)

    def apply(self, action: str, target: str = "memory", content: str = "", old_text: str = "") -> str:
        action, target = (action or "").strip().lower(), _check_target(target)
        content, old_text = content.replace("§", "").strip(), (old_text or "").strip()
        entries = self.entries(target)
        if action == "add":
            if not content:
                raise ValueError("content is required")
            if content in entries:
                return f"already present; {self.gauge(target, entries)}"
            new = [*entries, content]
        elif action in {"replace", "remove"}:
            hits = [i for i, entry in enumerate(entries) if old_text and old_text in entry]
            if len(hits) != 1:
                raise ValueError(f"old_text must match exactly one entry, matched {len(hits)}")
            if action == "replace" and not content:
                raise ValueError("content is required")
            new = list(entries)
            if action == "replace":
                new[hits[0]] = content
            else:
                del new[hits[0]]
        else:
            raise ValueError("action must be add, replace or remove")
        if _usage(new) > LIMITS[target]:
            listing = "\n".join(f"- {entry}" for entry in entries) or "(empty)"
            raise ValueError(
                f"{target} would exceed {LIMITS[target]} chars ({_usage(new)}); "
                f"replace or remove entries first. Current entries:\n{listing}"
            )
        self._write(target, new)
        return f"ok; {self.gauge(target, new)}"

    def snapshot(self) -> str:
        parts = []
        for target, title in TITLES.items():
            entries = self.entries(target)
            parts.append(f"## {title} [{self.gauge(target, entries)}]\n" + (SEP.join(entries) if entries else "(empty)"))
        return (
            "# Persistent memory\n"
            "Snapshot taken at run start. Save durable story facts and reader preferences with the `memory` tool.\n\n"
            + "\n\n".join(parts)
        )


def memory_snapshot(project: StoryProject) -> str:
    return MemoryStore(project.memory_dir).snapshot()


@register_tool("memory")
def _memory(state: RunState) -> BaseTool:
    store = MemoryStore(state.project.memory_dir)

    def memory(
        action: Literal["add", "replace", "remove"],
        target: Literal["memory", "user"] = "memory",
        content: str = "",
        old_text: str = "",
    ) -> str:
        return store.apply(action, target, content, old_text)

    return make_tool("memory", DESCRIPTION, memory)
