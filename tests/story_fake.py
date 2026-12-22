from __future__ import annotations

import itertools
import json
import re
from collections import deque
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

ROLE = re.compile(r"You are the (\w+) agent")
SCOPE = re.compile(r"Write scope for this run: (.+?)\. Any other write")
TARGET = re.compile(r"to (chapters/chapter-(\d+)\.md)")
_ids = itertools.count(1)

BRIEF = """---
language: ru
age: 5
reading_minutes: 3
tone: тёплый
heroes:
  - лисичка
ending: счастливый
---

# Бриф

Короткая сказка про лису.
"""
CHARACTERS = {
    "alisa": ("Алиса", "hero", "female", "small red fox cub"),
    "marfa": ("Марфа", "helper", "female", "old grey owl"),
}
PLACES = {"home-burrow": "Нора под корнями", "dark-forest": "Дремучий лес"}
PLOT = """# Лиса и пропавшая звезда

## Глава 1. Пропажа

- b1 | home-burrow | Алиса видит, что звезда над норой погасла.
- b2 | dark-forest | Алиса уходит в лес.

## Глава 2. Сова

- b3 | dark-forest | Сова Марфа дарит Алисе перо-фонарик.
- b4 | home-burrow | Звезда снова горит над норой.
"""
FIXED_PLOT = PLOT.replace("Алиса уходит в лес.", "Алиса уходит в лес искать звезду.")
CHAPTERS = {
    1: "## Глава 1. Пропажа\n\nЖила-была лисичка Алиса. Однажды звезда над норой погасла, и Алиса ушла в лес.",
    2: "## Глава 2. Сова\n\nВ лесу сова Марфа подарила Алисе перо-фонарик. Звезда снова зажглась над норой.",
}
PLAN_CRITIC = '# Критика: план\n\n1. [major] plot.md | "Алиса уходит в лес" | Нет причины уйти. Причина должна быть в b2.\n'
CLEAN_CRITIC = "# Критика: {stage}\n\nЗамечаний нет.\n"
PASS = {"verdict": "pass", "score": 8, "reasons": ["план держится"]}


def character_card(card_id: str) -> str:
    name, role, gender, look = CHARACTERS[card_id]
    return (
        f"---\nid: {card_id}\nname: {name}\nrole: {role}\ngender: {gender}\n"
        f"appearance:\n  - {look}\n  - green scarf\n  - white tail tip\ntraits:\n  - добрая\n---\n\n# {name}\n"
    )


def place_card(place_id: str) -> str:
    return f"---\nid: {place_id}\nname: {PLACES[place_id]}\nmood: тихое\nsensory:\n  - мох\n  - шорох\n  - хвоя\nbeats: []\n---\n\n# {PLACES[place_id]}\n"


@dataclass
class Turn:
    writes: list[tuple[str, str]] = field(default_factory=list)
    text: str = "готово"


@dataclass
class Call:
    role: str
    scope: str
    task: str
    tools: list[str]


class StoryFake:
    def __init__(
        self,
        plan_verdicts: list[dict[str, Any]] | None = None,
        draft_verdicts: list[dict[str, Any]] | None = None,
        plan_critic: str = PLAN_CRITIC,
        draft_critics: list[str] | None = None,
        draft_fix: dict[str, str] | None = None,
    ) -> None:
        self.verdicts = {"plan": deque(plan_verdicts or []), "draft": deque(draft_verdicts or [])}
        self.plan_critic = plan_critic
        self.draft_critics = deque(draft_critics or [])
        self.draft_fix = draft_fix or {}
        self.calls: list[Call] = []
        self.tool_results: list[tuple[str, str]] = []
        self.models: list[str] = []

    def factory(self, model: str, **kwargs: Any) -> StoryFake:
        self.models.append(model)
        return self

    def bind_tools(self, tools: list[Any], **kwargs: Any) -> _Bound:
        return _Bound(self, [tool.name for tool in tools], kwargs.get("tool_choice"))

    def invoke(self, messages: list[Any]) -> AIMessage:
        return _Bound(self, [], None).invoke(messages)

    def roles(self) -> list[str]:
        return [call.role for call in self.calls]

    def turn(self, role: str, scope: str, task: str) -> Turn:
        if role == "interviewer":
            return Turn([("brief.md", BRIEF)])
        if role == "cast":
            return Turn([(f"bible/characters/{cid}.md", character_card(cid)) for cid in CHARACTERS])
        if role == "locator":
            return Turn([(f"bible/places/{pid}.md", place_card(pid)) for pid in PLACES])
        if role == "planner":
            return Turn([("plot.md", PLOT)])
        if role == "critic":
            if scope == "critic/plan.md":
                return Turn([(scope, self.plan_critic)])
            return Turn([(scope, self.draft_critics[0] if self.draft_critics else CLEAN_CRITIC.format(stage="черновик"))])
        if role == "fixer":
            if "critic/plan.md" in task:
                return Turn([("plot.md", FIXED_PLOT), ("bible/places/dark-forest.md", "invented")], "1 fixed")
            return Turn([(path, self.draft_fix[path]) for path in scope.split(", ")], "1 fixed")
        if role == "reviewer":
            gate = "plan" if task.startswith("Plan gate") else "draft"
            queue = self.verdicts[gate]
            return Turn(text=json.dumps(queue.popleft() if queue else PASS, ensure_ascii=False))
        if role == "writer":
            path, number = TARGET.search(task).groups()
            body = CHAPTERS[int(number)]
            return Turn([(path, body + (" Алиса больше не боится." if "Revision" in task else ""))])
        if role == "illustrator":
            return Turn([("illustrations/prompts.md", "# Illustration prompts\n\n## ch1-1\n\n- prompt: small red fox cub\n")])
        raise AssertionError(f"unexpected role {role}")


class _Bound:
    def __init__(self, fake: StoryFake, tools: list[str], tool_choice: str | None) -> None:
        self.fake, self.tools, self.tool_choice = fake, tools, tool_choice

    def invoke(self, messages: list[Any]) -> AIMessage:
        system = messages[0].content
        role = ROLE.search(system).group(1)
        scope = (SCOPE.search(system) or [None, ""])[1]
        task = next(m.content for m in messages[1:] if isinstance(m, HumanMessage))
        last = messages[-1]
        turn = self.fake.turn(role, scope, task)
        if isinstance(last, ToolMessage):
            results = [m for m in reversed(messages) if isinstance(m, ToolMessage)]
            self.fake.tool_results.extend((role, m.content) for m in results[: len(turn.writes)])
            return AIMessage(content=turn.text)
        self.fake.calls.append(Call(role, scope, task, self.tools))
        if role == "critic" and scope == "critic/draft.md" and self.fake.draft_critics:
            self.fake.draft_critics.popleft()
        if not turn.writes or self.tool_choice == "none":
            return AIMessage(content=turn.text)
        calls = [{"id": f"w{next(_ids)}", "name": "write_file", "args": {"path": p, "content": c}} for p, c in turn.writes]
        return AIMessage(content="", tool_calls=calls)


PNG_B64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


class FakeImages:
    def __init__(self, url: bool = False) -> None:
        self.calls: list[dict[str, Any]] = []
        self.url = url
        self.images = self

    def generate(self, **kwargs: Any) -> SimpleNamespace:
        self.calls.append(kwargs)
        item = SimpleNamespace(b64_json=None, url=f"data:image/png;base64,{PNG_B64}") if self.url else SimpleNamespace(b64_json=PNG_B64, url=None)
        return SimpleNamespace(data=[item])


class ExplodingChat:
    def factory(self, model: str, **kwargs: Any) -> ExplodingChat:
        raise AssertionError("no model call expected")
