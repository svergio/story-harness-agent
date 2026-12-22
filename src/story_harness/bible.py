from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any, TypeVar

import yaml

from story_harness.domain import (
    Billing,
    CharacterCard,
    CriticIssue,
    CriticReport,
    Gender,
    PlaceCard,
    PlotBeat,
    PlotChapter,
    PlotPlan,
    ReviewVerdict,
    Severity,
    Stage,
    StoryBrief,
    StoryProject,
    Verdict,
)
from story_harness.skills import parse_frontmatter
from story_harness.textutil import extract_json, wpm_for_age

STYLE_ID = "style"
VISUAL_LOCK_INTRO = "Copy these lines verbatim into every image prompt. Never paraphrase, translate or reorder them."
CHAPTER_WORD = {"ru": "Глава", "uk": "Розділ", "en": "Chapter", "de": "Kapitel", "fr": "Chapitre", "es": "Capítulo"}
TARGET_WORDS = re.compile(r"^target_words:\s*\d+\s*$", re.MULTILINE)

HEADING = re.compile(r"^#\s+(.+?)\s*#*\s*$")
SECTION = re.compile(r"^##\s+(.*?)\s*$")
CHAPTER = re.compile(r"^\S+\s+(\d+)\s*[.:)]?\s*(.*)$")
BEAT_LINE = re.compile(r"^[-*]\s+(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*$")
CRITIC_LINE = re.compile(r"^\d+[.)]\s*\[\s*(\w+)\s*\]\s*(.+?)\s*\|\s*(.*?)\s*\|\s*(.+?)\s*$")
LOCK_BLOCK = re.compile(r"^##\s+(\S+)\s*\n(.*?)(?=^##\s|\Z)", re.MULTILINE | re.DOTALL)
TOKENS_LINE = re.compile(r"^-\s*tokens:\s*(.+?)\s*$", re.MULTILINE)
Card = TypeVar("Card", CharacterCard, PlaceCard)
QUOTES = "\"'«»“”„`"

TRANSLIT = dict(
    zip(
        "абвгдеёжзийклмнопрстуфхцчшщъыьэюяіїєґ",
        ["a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t", "u", "f",
         "kh", "ts", "ch", "sh", "shch", "", "y", "", "e", "yu", "ya", "i", "yi", "ye", "g"],
        strict=True,
    )
)


def slug_id(text: str) -> str:
    latin = "".join(TRANSLIT.get(ch, ch) for ch in (text or "").lower())
    slug = re.sub(r"[^a-z0-9]+", "-", latin).strip("-")[:64].strip("-")
    if not slug:
        raise ValueError(f"cannot build an id from {text!r}")
    return slug


def write_text(path: Path, text: str) -> bool:
    if path.is_file() and path.read_text(encoding="utf-8") == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
    return True


def _frontmatter(meta: dict[str, Any]) -> str:
    present = {key: value for key, value in meta.items() if value is not None}
    return "---\n" + yaml.safe_dump(present, allow_unicode=True, sort_keys=False, width=1000) + "---\n"


def _split(text: str) -> tuple[dict[str, Any], str | None, str]:
    meta, body = parse_frontmatter(text)
    lines = body.strip().splitlines()
    title = None
    if lines and (match := HEADING.match(lines[0])):
        title, lines = match.group(1), lines[1:]
    return meta, title, "\n".join(lines).strip()


def _tokens(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    items = value.split(",") if isinstance(value, str) else value if isinstance(value, list | tuple) else [value]
    return tuple(text for text in (str(item).strip() for item in items) if text)


def _require(meta: dict[str, Any], keys: Iterable[str], kind: str) -> None:
    missing = [key for key in keys if meta.get(key) in (None, "", [])]
    if missing:
        raise ValueError(f"{kind} card frontmatter is missing: {', '.join(missing)}")


def _optional_int(value: Any) -> int | None:
    return None if value in (None, "") else int(value)


def render_character(card: CharacterCard) -> str:
    meta = {
        "id": card.id,
        "name": card.name,
        "role": card.role,
        "gender": card.gender.value,
        "age": card.age,
        "billing": card.billing.value,
        "appearance": list(card.appearance),
        "traits": list(card.traits),
    }
    notes = f"\n{card.notes.strip()}\n" if card.notes.strip() else ""
    return f"{_frontmatter(meta)}\n# {card.name}\n{notes}"


def parse_character(text: str) -> CharacterCard:
    meta, _, body = _split(text)
    _require(meta, ("id", "name", "role", "gender", "appearance"), "character")
    gender = str(meta["gender"]).strip().lower()
    if gender not in {g.value for g in Gender}:
        raise ValueError(f"character gender must be male, female or neuter, got {gender!r}")
    billing = str(meta.get("billing") or Billing.MAIN.value).strip().lower()
    if billing not in {b.value for b in Billing}:
        raise ValueError(f"character billing must be main or supporting, got {billing!r}")
    return CharacterCard(
        id=str(meta["id"]).strip(),
        name=str(meta["name"]).strip(),
        role=str(meta["role"]).strip(),
        gender=Gender(gender),
        appearance=_tokens(meta["appearance"]),
        traits=_tokens(meta.get("traits")),
        notes=body,
        age=_optional_int(meta.get("age")),
        billing=Billing(billing),
    )


def render_place(card: PlaceCard) -> str:
    meta = {"id": card.id, "name": card.name, "mood": card.mood, "sensory": list(card.sensory), "beats": list(card.beats)}
    description = f"\n{card.description.strip()}\n" if card.description.strip() else ""
    return f"{_frontmatter(meta)}\n# {card.name}\n{description}"


def parse_place(text: str) -> PlaceCard:
    meta, _, body = _split(text)
    _require(meta, ("id", "name"), "place")
    mood = str(meta.get("mood") or "").strip()
    return PlaceCard(
        id=str(meta["id"]).strip(),
        name=str(meta["name"]).strip(),
        description=body,
        mood=mood or None,
        sensory=_tokens(meta.get("sensory")),
        beats=_tokens(meta.get("beats")),
    )


def target_words(brief: StoryBrief) -> int | None:
    if not brief.reading_minutes or not brief.age:
        return None
    return round(brief.reading_minutes * wpm_for_age(brief.age))


def render_brief(brief: StoryBrief) -> str:
    meta = {
        "language": brief.language,
        "audience": brief.audience,
        "age": brief.age,
        "rating": brief.rating,
        "genre": brief.genre,
        "setting": brief.setting,
        "reading_minutes": brief.reading_minutes,
        "tone": brief.tone,
        "heroes": list(brief.heroes),
        "cast_mains": brief.cast_mains,
        "cast_supporting": brief.cast_supporting,
        "ending": brief.ending,
        "content": brief.content,
        "avoid": list(brief.avoid) if brief.avoid else None,
    }
    heading = "Бриф" if brief.language == "ru" else "Brief"
    body = brief.prompt.strip()
    words = target_words(brief)
    if words is not None:
        body = f"{body}\n\ntarget_words: {words}" if body else f"target_words: {words}"
    return f"{_frontmatter(meta)}\n# {heading}\n\n{body}\n"


def parse_brief(text: str) -> StoryBrief:
    meta, _, body = _split(text)
    heroes = _tokens(meta.get("heroes"))
    cast_mains = _optional_int(meta.get("cast_mains"))
    if cast_mains is None and heroes:
        cast_mains = len(heroes)
    return StoryBrief(
        prompt=TARGET_WORDS.sub("", body).strip(),
        age=_optional_int(meta.get("age")),
        reading_minutes=_optional_int(meta.get("reading_minutes")),
        tone=str(meta["tone"]).strip() if meta.get("tone") else None,
        heroes=heroes,
        ending=str(meta["ending"]).strip() if meta.get("ending") else None,
        language=str(meta.get("language") or "ru").strip(),
        audience=str(meta["audience"]).strip() if meta.get("audience") else None,
        rating=str(meta["rating"]).strip() if meta.get("rating") else None,
        genre=str(meta["genre"]).strip() if meta.get("genre") else None,
        setting=str(meta["setting"]).strip() if meta.get("setting") else None,
        content=str(meta["content"]).strip() if meta.get("content") else None,
        avoid=_tokens(meta.get("avoid")),
        cast_mains=cast_mains,
        cast_supporting=_optional_int(meta.get("cast_supporting")),
    )


def style_for_brief(brief: StoryBrief | None) -> tuple[str, ...]:
    if brief is None:
        return ("story illustration",)
    genre = (brief.genre or "").lower()
    setting = (brief.setting or "").strip()
    if "сказк" in genre or "fairy" in genre:
        return ("children's book illustration", "soft watercolor", "warm light")
    tokens = [f"{brief.genre or 'story'} illustration"]
    if setting:
        tokens.append(setting)
    tokens.append("cinematic lighting")
    return tuple(tokens)


def chapter_word(language: str) -> str:
    return CHAPTER_WORD.get(language, CHAPTER_WORD["en"])


def render_plot(plan: PlotPlan, language: str = "ru") -> str:
    word = chapter_word(language)
    parts = [f"# {plan.title}"]
    for number, chapter in enumerate(plan.chapters, 1):
        heading = f"## {word} {number}. {chapter.title}".rstrip()
        lines = "\n".join(f"- {beat.id} | {beat.place_id} | {beat.summary}" for beat in chapter.beats)
        parts.append(f"{heading}\n\n{lines}")
    return "\n\n".join(parts) + "\n"


def parse_plot(text: str) -> PlotPlan:
    title: str | None = None
    chapters: list[tuple[str, list[PlotBeat]]] = []
    in_chapter = False
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if title is None and (match := HEADING.match(line)):
            title = match.group(1)
        elif match := SECTION.match(line):
            chapter = CHAPTER.match(match.group(1))
            in_chapter = chapter is not None
            if in_chapter:
                expected = len(chapters) + 1
                if int(chapter.group(1)) != expected:
                    raise ValueError(f"plot.md line {number}: expected chapter {expected}, got {chapter.group(1)}")
                chapters.append((chapter.group(2).strip(), []))
        elif in_chapter and line[:2] in {"- ", "* "}:
            beat = BEAT_LINE.match(line)
            if not beat:
                raise ValueError(f"plot.md line {number}: beat must be '- <beat id> | <place id> | <summary>'")
            beat_id, place_id, summary = beat.groups()
            try:
                chapters[-1][1].append(PlotBeat(beat_id.strip(QUOTES + " "), place_id.strip(QUOTES + " "), summary))
            except ValueError as exc:
                raise ValueError(f"plot.md line {number}: {exc}") from None
    if not title:
        raise ValueError("plot.md needs a '# Title' heading")
    return PlotPlan(title=title, chapters=tuple(PlotChapter(name, tuple(beats)) for name, beats in chapters))


def link_beats(places: Iterable[PlaceCard], plan: PlotPlan) -> tuple[PlaceCard, ...]:
    by_place = plan.beats_by_place()
    return tuple(replace(place, beats=by_place.get(place.id, ())) for place in places)


def render_locations(plan: PlotPlan, places: Iterable[PlaceCard]) -> str:
    cards = {place.id: place for place in places}
    beats = plan.beats
    route = [beat.place_id for i, beat in enumerate(beats) if i == 0 or beats[i - 1].place_id != beat.place_id]
    by_place = plan.beats_by_place()
    order = [*dict.fromkeys(route), *(pid for pid in cards if pid not in by_place)]
    blocks = []
    for pid in order:
        card = cards.get(pid)
        lines = [f"## {pid}: {card.name if card else '(no card)'}", "", f"- beats: {', '.join(by_place.get(pid, ())) or 'none'}"]
        if card and card.mood:
            lines.append(f"- mood: {card.mood}")
        blocks.append("\n".join(lines))
    return "# Места\n\nМаршрут: " + " -> ".join(route) + "\n\n" + "\n\n".join(blocks) + "\n"


def prompt_tokens(card: CharacterCard) -> str:
    return ", ".join(token.strip() for token in card.appearance if token.strip())


def render_visual_lock(cards: Iterable[CharacterCard], style: Iterable[str] = ()) -> str:
    blocks = []
    style_line = ", ".join(token.strip() for token in style if token.strip())
    if style_line:
        blocks.append(f"## {STYLE_ID}\n\n- tokens: {style_line}")
    for card in cards:
        if card.id == STYLE_ID:
            raise ValueError(f"character id {STYLE_ID!r} is reserved in visual-lock.md")
        blocks.append(f"## {card.id}\n\n- name: {card.name}\n- tokens: {prompt_tokens(card)}")
    return "# Visual lock\n\n" + VISUAL_LOCK_INTRO + "\n\n" + "\n\n".join(blocks) + "\n"


def parse_visual_lock(text: str) -> dict[str, str]:
    locked = {}
    for block_id, block in LOCK_BLOCK.findall(text):
        tokens = TOKENS_LINE.search(block)
        if tokens:
            locked[block_id] = tokens.group(1)
    return locked


def render_critic(report: CriticReport, title: str | None = None) -> str:
    heading = title or f"Критика: {'план' if report.stage is Stage.PLAN else 'черновик'}"
    if not report.issues:
        return f"# {heading}\n\nЗамечаний нет.\n"
    order = {Severity.REPLAN: 0, Severity.BLOCKER: 1, Severity.MAJOR: 2, Severity.MINOR: 3}
    issues = sorted(report.issues, key=lambda issue: order[issue.severity])
    lines = [f'{n}. [{i.severity.value}] {i.target} | "{i.quote}" | {i.note}' for n, i in enumerate(issues, 1)]
    return f"# {heading}\n\n" + "\n".join(lines) + "\n"


def parse_critic(text: str, stage: Stage) -> CriticReport:
    issues = []
    for line in text.splitlines():
        match = CRITIC_LINE.match(line.strip())
        if not match:
            continue
        severity, target, quote, note = match.groups()
        known = {s.value for s in Severity}
        issues.append(
            CriticIssue(
                severity=Severity(severity.lower()) if severity.lower() in known else Severity.MAJOR,
                target=target.strip(QUOTES + " ").lstrip("/"),
                note=note.strip(),
                quote=quote.strip(QUOTES + " "),
            )
        )
    return CriticReport(stage=stage, issues=tuple(issues))


def parse_verdict(text: str, stage: Stage) -> ReviewVerdict:
    data = extract_json(text)
    if not isinstance(data, dict) or str(data.get("verdict", "")).strip().lower() not in {v.value for v in Verdict}:
        return ReviewVerdict(stage, Verdict.FAIL, reasons=("reviewer reply is not a JSON verdict",))
    reasons = data.get("reasons") or ()
    try:
        score = max(0.0, min(10.0, float(data["score"]))) if data.get("score") is not None else None
    except (TypeError, ValueError):
        score = None
    return ReviewVerdict(
        stage=stage,
        verdict=Verdict(str(data["verdict"]).strip().lower()),
        reasons=tuple(str(r) for r in ([reasons] if isinstance(reasons, str) else reasons)),
        score=score,
    )


def write_character(project: StoryProject, card: CharacterCard) -> bool:
    return write_text(project.character_card(card.id), render_character(card))


def read_character(project: StoryProject, card_id: str) -> CharacterCard:
    return _read_card(project.character_card(card_id), parse_character)


def read_characters(project: StoryProject) -> tuple[CharacterCard, ...]:
    return tuple(_read_card(path, parse_character) for path in sorted(project.characters_dir.glob("*.md")))


def write_place(project: StoryProject, card: PlaceCard) -> bool:
    return write_text(project.place_card(card.id), render_place(card))


def read_place(project: StoryProject, card_id: str) -> PlaceCard:
    return _read_card(project.place_card(card_id), parse_place)


def read_places(project: StoryProject) -> tuple[PlaceCard, ...]:
    return tuple(_read_card(path, parse_place) for path in sorted(project.places_dir.glob("*.md")))


def _read_card(path: Path, parse: Callable[[str], Card]) -> Card:
    card = parse(path.read_text(encoding="utf-8"))
    if card.id != path.stem:
        raise ValueError(f"{path.name}: frontmatter id {card.id!r} does not match the file name")
    return card


def write_visual_lock(project: StoryProject, style: Iterable[str] = ()) -> bool:
    return write_text(project.visual_lock, render_visual_lock(read_characters(project), style))


def read_visual_lock(project: StoryProject) -> dict[str, str]:
    return parse_visual_lock(project.visual_lock.read_text(encoding="utf-8"))


def write_brief(project: StoryProject, brief: StoryBrief) -> bool:
    return write_text(project.brief, render_brief(brief))


def read_brief(project: StoryProject) -> StoryBrief:
    return parse_brief(project.brief.read_text(encoding="utf-8"))


def write_plot(project: StoryProject, plan: PlotPlan, language: str = "ru") -> bool:
    return write_text(project.plot, render_plot(plan, language))


def read_plot(project: StoryProject) -> PlotPlan:
    return parse_plot(project.plot.read_text(encoding="utf-8"))


def write_locations(project: StoryProject) -> bool:
    return write_text(project.locations, render_locations(read_plot(project), read_places(project)))


def sync_place_beats(project: StoryProject) -> tuple[str, ...]:
    places = link_beats(read_places(project), read_plot(project))
    return tuple(place.id for place in places if write_place(project, place))


def read_meta(project: StoryProject) -> dict[str, Any]:
    if not project.meta.is_file():
        return {}
    data = json.loads(project.meta.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def update_meta(project: StoryProject, **fields: Any) -> bool:
    meta = {**read_meta(project), **fields}
    return write_text(project.meta, json.dumps(meta, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
