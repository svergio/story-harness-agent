from __future__ import annotations

import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Literal

Status = Literal["pending", "in_progress", "done", "blocked"]
STATUSES: tuple[str, ...] = ("pending", "in_progress", "done", "blocked")


@dataclass(frozen=True)
class PlanItem:
    id: str
    title: str
    status: str = "pending"


class PlanBoard:
    def __init__(self, path: Path) -> None:
        self.path = path

    def items(self) -> list[PlanItem]:
        if not self.path.is_file():
            return []
        return [PlanItem(**row) for row in json.loads(self.path.read_text(encoding="utf-8"))]

    def add(self, title: str, item_id: str = "") -> PlanItem:
        title = (title or "").strip()
        if not title:
            raise ValueError("plan item needs a title")
        items = self.items()
        for item in items:
            if item.id == item_id or item.title.casefold() == title.casefold():
                return item
        taken = {item.id for item in items}
        if not item_id:
            n = len(items) + 1
            while f"p{n}" in taken:
                n += 1
            item_id = f"p{n}"
        item = PlanItem(id=item_id, title=title)
        self._save([*items, item])
        return item

    def update(self, item_id: str, *, status: str | None = None, title: str | None = None) -> PlanItem:
        if status is not None and status not in STATUSES:
            raise ValueError(f"status must be one of {', '.join(STATUSES)}")
        items = self.items()
        for i, item in enumerate(items):
            if item.id == item_id:
                items[i] = replace(item, status=status or item.status, title=(title or "").strip() or item.title)
                self._save(items)
                return items[i]
        raise KeyError(f"no plan item {item_id!r}")

    def view(self) -> str:
        items = self.items()
        if not items:
            return "(plan board is empty)"
        return "\n".join(f"- [{item.status}] {item.id}: {item.title}" for item in items)

    def _save(self, items: list[PlanItem]) -> None:
        text = json.dumps([asdict(item) for item in items], ensure_ascii=False, indent=2) + "\n"
        if self.path.is_file() and self.path.read_text(encoding="utf-8") == text:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(self.path)
