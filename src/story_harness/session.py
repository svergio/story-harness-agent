from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from langchain_core.messages import BaseMessage, messages_from_dict, messages_to_dict

from story_harness.llm import content_text


class SessionLog:
    def __init__(self, path: Path) -> None:
        self.path = path

    def append(self, role: str, messages: list[BaseMessage], *, run_id: str = "", meta: dict[str, Any] | None = None) -> None:
        record = {
            "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "role": role,
            "run_id": run_id,
            "meta": meta or {},
            "messages": messages_to_dict(messages),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    def records(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        out = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return out

    def load(self, role: str | None = None, *, max_chars: int = 60_000) -> list[BaseMessage]:
        # Whole runs only, newest first, so a tool call is never separated from its result.
        picked: list[list[BaseMessage]] = []
        total = 0
        for record in reversed(self.records()):
            if role and record.get("role") != role:
                continue
            messages = messages_from_dict(record.get("messages") or [])
            size = sum(len(content_text(m.content)) for m in messages)
            if picked and total + size > max_chars:
                break
            picked.insert(0, messages)
            total += size
        return [message for run in picked for message in run]
