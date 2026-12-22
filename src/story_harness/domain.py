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
    REPLAN = "replan"


class Gender(str, Enum):
    MALE = "male"
    FEMALE = "female"
    NEUTER = "neuter"


class Billing(str, Enum):
    MAIN = "main"
    SUPPORTING = "supporting"


RATINGS = ("0+", "6+", "12+", "16+", "18+")
EXPLICIT_MARKERS = ("18+", "эротик", "erotica", "explicit sex", "explicit")
NEGATED_EXPLICIT = ("без эротик", "no erotica", "without erotica", "non-explicit")


def check_id(kind: str, value: str) -> None:
    if not SLUG_PATTERN.match(value or ""):
        raise ValueError(f"invalid {kind} id: {value!r}")


def needs_uncensored(*, brief: StoryBrief | None = None, request: str = "") -> bool:
    blob = (request or "").lower()
    if brief is not None:
        blob += f" {brief.rating or ''} {brief.content or ''} {brief.audience or ''}".lower()
    for phrase in NEGATED_EXPLICIT:
        blob = blob.replace(phrase, " ")
    return any(marker in blob for marker in EXPLICIT_MARKERS)


@dataclass(frozen=True)
class StoryBrief:
    prompt: str
    age: int | None = None
    reading_minutes: int | None = None
    tone: str | None = None
    heroes: tuple[str, ...] = ()
    ending: str | None = None
    language: str = "ru"
    audience: str | None = None
    rating: str | None = None
    genre: str | None = None
    setting: str | None = None
    content: str | None = None
    avoid: tuple[str, ...] = ()
    cast_mains: int | None = None
    cast_supporting: int | None = None

    def missing_fields(self) -> tuple[str, ...]:
        required: dict[str, object] = {
            "audience": self.audience,
            "age": self.age,
            "rating": self.rating,
            "genre": self.genre,
            "setting": self.setting,
            "reading_minutes": self.reading_minutes,
            "tone": self.tone,
            "heroes": self.heroes,
            "cast_mains": self.cast_mains,
            "cast_supporting": self.cast_supporting,
            "ending": self.ending,
            "content": self.content,
        }
        missing = []
        for name, value in required.items():
            if name == "cast_supporting":
                if value is None:
                    missing.append(name)
            elif not value:
                missing.append(name)
        return tuple(missing)

    def digest(self) -> str:
        heroes = ", ".join(self.heroes) if self.heroes else "-"
        avoid = ", ".join(self.avoid) if self.avoid else "-"
        return (
            f"audience: {self.audience or '-'}; age: {self.age or '-'}; rating: {self.rating or '-'}; "
            f"genre: {self.genre or '-'}; setting: {self.setting or '-'}; tone: {self.tone or '-'}; "
            f"ending: {self.ending or '-'}; content: {self.content or '-'}; avoid: {avoid}; "
            f"heroes: {heroes}; cast_mains: {self.cast_mains if self.cast_mains is not None else '-'}; "
            f"cast_supporting: {self.cast_supporting if self.cast_supporting is not None else '-'}; "
            f"reading_minutes: {self.reading_minutes or '-'}"
        )


@dataclass(frozen=True)
class CharacterCard:
    id: str
    name: str
    role: str
    gender: Gender
    appearance: tuple[str, ...]
    traits: tuple[str, ...] = ()
    notes: str = ""
    age: int | None = None
    billing: Billing = Billing.MAIN

    def __post_init__(self) -> None:
        check_id("character", self.id)
        if not self.name.strip():
            raise ValueError(f"character {self.id} needs a name")
        if not any(token.strip() for token in self.appearance):
            raise ValueError(f"character {self.id} needs appearance tokens")


@dataclass(frozen=True)
class PlaceCard:
    id: str
    name: str
    description: str = ""
    mood: str | None = None
    sensory: tuple[str, ...] = ()
    beats: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        check_id("place", self.id)
        if not self.name.strip():
            raise ValueError(f"place {self.id} needs a name")


@dataclass(frozen=True)
class PlotBeat:
    id: str
    place_id: str
    summary: str

    def __post_init__(self) -> None:
        check_id("beat", self.id)
        check_id("place", self.place_id)


@dataclass(frozen=True)
class PlotChapter:
    title: str
    beats: tuple[PlotBeat, ...]

    def __post_init__(self) -> None:
        if not self.beats:
            raise ValueError(f"chapter {self.title!r} needs at least one beat")


@dataclass(frozen=True)
class PlotPlan:
    title: str
    chapters: tuple[PlotChapter, ...]

    def __post_init__(self) -> None:
        if not self.chapters:
            raise ValueError("PlotPlan needs at least one chapter")
        ids = [beat.id for beat in self.beats]
        if len(ids) != len(set(ids)):
            raise ValueError(f"duplicate beat ids in plot: {sorted({i for i in ids if ids.count(i) > 1})}")

    @property
    def beats(self) -> tuple[PlotBeat, ...]:
        return tuple(beat for chapter in self.chapters for beat in chapter.beats)

    def unknown_places(self, places: tuple[PlaceCard, ...]) -> tuple[str, ...]:
        known = {place.id for place in places}
        return tuple(dict.fromkeys(beat.place_id for beat in self.beats if beat.place_id not in known))

    def unused_places(self, places: tuple[PlaceCard, ...]) -> tuple[str, ...]:
        used = {beat.place_id for beat in self.beats}
        return tuple(place.id for place in places if place.id not in used)

    def beats_by_place(self) -> dict[str, tuple[str, ...]]:
        found: dict[str, list[str]] = {}
        for beat in self.beats:
            found.setdefault(beat.place_id, []).append(beat.id)
        return {place: tuple(ids) for place, ids in found.items()}


@dataclass(frozen=True)
class CriticIssue:
    severity: Severity
    target: str
    note: str
    quote: str = ""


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
    faker_seed: int | None = None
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
    def meta(self) -> Path:
        return self.root / "project.json"

    def character_card(self, card_id: str) -> Path:
        check_id("character", card_id)
        return self.characters_dir / f"{card_id}.md"

    def place_card(self, card_id: str) -> Path:
        check_id("place", card_id)
        return self.places_dir / f"{card_id}.md"

    @property
    def plan_json(self) -> Path:
        return self.root / "plan.json"

    @property
    def session_log(self) -> Path:
        return self.root / "session.jsonl"
