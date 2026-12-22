from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path

SLUG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


class Verdict(str, Enum):
    PASS = "pass"
    FAIL = "fail"


class Stage(str, Enum):
    PLAN = "plan"
    DRAFT = "draft"


class Severity(str, Enum):
    MINOR = "minor"
    MAJOR = "major"
    BLOCKER = "blocker"


@dataclass(frozen=True)
class StoryBrief:
    prompt: str
    age: int | None = None
    reading_minutes: int | None = None
    tone: str | None = None
    heroes: tuple[str, ...] = ()
    ending: str | None = None

    def missing_fields(self) -> tuple[str, ...]:
        required = {
            "age": self.age,
            "reading_minutes": self.reading_minutes,
            "tone": self.tone,
            "heroes": self.heroes,
            "ending": self.ending,
        }
        return tuple(name for name, value in required.items() if not value)


@dataclass(frozen=True)
class CharacterCard:
    id: str
    name: str
    role: str
    appearance: tuple[str, ...]
    traits: tuple[str, ...] = ()


@dataclass(frozen=True)
class PlaceCard:
    id: str
    name: str
    description: str
    mood: str | None = None


@dataclass(frozen=True)
class PlotBeat:
    summary: str
    place_id: str


@dataclass(frozen=True)
class PlotPlan:
    title: str
    beats: tuple[PlotBeat, ...]

    def __post_init__(self) -> None:
        if not self.beats:
            raise ValueError("PlotPlan needs at least one beat")

    def unknown_places(self, places: tuple[PlaceCard, ...]) -> tuple[str, ...]:
        known = {place.id for place in places}
        return tuple(beat.place_id for beat in self.beats if beat.place_id not in known)


@dataclass(frozen=True)
class CriticIssue:
    severity: Severity
    target: str
    note: str


@dataclass(frozen=True)
class CriticReport:
    stage: Stage
    issues: tuple[CriticIssue, ...] = ()

    @property
    def blocking(self) -> bool:
        return any(issue.severity is not Severity.MINOR for issue in self.issues)


@dataclass(frozen=True)
class FixPatch:
    target: str
    old: str
    new: str
    reason: str

    def __post_init__(self) -> None:
        if self.old == self.new:
            raise ValueError("FixPatch must change the target text")


@dataclass(frozen=True)
class ReviewVerdict:
    stage: Stage
    verdict: Verdict
    reasons: tuple[str, ...] = ()
    score: float | None = None

    @property
    def passed(self) -> bool:
        return self.verdict is Verdict.PASS


@dataclass(frozen=True)
class StoryProject:
    slug: str
    root: Path
    faker_seed: int = 0
    plan_verdict: ReviewVerdict | None = field(default=None)
    draft_verdict: ReviewVerdict | None = field(default=None)

    def __post_init__(self) -> None:
        if not SLUG_PATTERN.match(self.slug):
            raise ValueError(f"invalid slug: {self.slug!r}")
        if self.plan_verdict and self.plan_verdict.stage is not Stage.PLAN:
            raise ValueError("plan_verdict must be a plan-stage verdict")
        if self.draft_verdict and self.draft_verdict.stage is not Stage.DRAFT:
            raise ValueError("draft_verdict must be a draft-stage verdict")
        if self.draft_verdict and not self.can_write():
            raise ValueError("draft verdict requires a passed plan verdict")

    @classmethod
    def under(cls, stories_dir: Path, slug: str, **kwargs) -> StoryProject:
        return cls(slug=slug, root=stories_dir / slug, **kwargs)

    def with_verdict(self, verdict: ReviewVerdict) -> StoryProject:
        if verdict.stage is Stage.PLAN:
            return replace(self, plan_verdict=verdict, draft_verdict=None)
        return replace(self, draft_verdict=verdict)

    def can_write(self) -> bool:
        return self.plan_verdict is not None and self.plan_verdict.passed

    def can_illustrate(self) -> bool:
        return (
            self.draft_verdict is not None
            and self.draft_verdict.passed
            and self.visual_lock.is_file()
        )

    @property
    def brief(self) -> Path:
        return self.root / "brief.md"

    @property
    def bible_dir(self) -> Path:
        return self.root / "bible"

    @property
    def characters_dir(self) -> Path:
        return self.bible_dir / "characters"

    @property
    def places_dir(self) -> Path:
        return self.bible_dir / "places"

    @property
    def visual_lock(self) -> Path:
        return self.bible_dir / "visual-lock.md"

    @property
    def plot(self) -> Path:
        return self.root / "plot.md"

    @property
    def locations(self) -> Path:
        return self.root / "locations.md"

    def critic_report(self, stage: Stage) -> Path:
        return self.root / "critic" / f"{stage.value}.md"

    @property
    def draft(self) -> Path:
        return self.root / "draft.md"

    @property
    def story(self) -> Path:
        return self.root / "story.md"

    @property
    def pdf(self) -> Path:
        return self.root / "story.pdf"

    @property
    def illustrations_dir(self) -> Path:
        return self.root / "illustrations"

    @property
    def character_sheets_dir(self) -> Path:
        return self.root / "character-sheets"

    @property
    def memory_dir(self) -> Path:
        return self.root / "memory"

    @property
    def plan_json(self) -> Path:
        return self.root / "plan.json"

    @property
    def session_log(self) -> Path:
        return self.root / "session.jsonl"
