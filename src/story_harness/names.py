from __future__ import annotations

import secrets
from dataclasses import dataclass, replace
from typing import Literal

from faker import Faker
from langchain_core.tools import BaseTool

from story_harness.bible import read_meta, slug_id, update_meta
from story_harness.domain import Gender, StoryProject
from story_harness.tools import RunState, make_tool, register_tool

LOCALE = "ru_RU"
MAX_SUGGESTIONS = 20
MAX_ATTEMPTS = 500

ADJECTIVES = (
    ("Дремучий", "Дремучая", "Дремучее"),
    ("Серебряный", "Серебряная", "Серебряное"),
    ("Тихий", "Тихая", "Тихое"),
    ("Звёздный", "Звёздная", "Звёздное"),
    ("Туманный", "Туманная", "Туманное"),
    ("Золотой", "Золотая", "Золотое"),
    ("Синий", "Синяя", "Синее"),
    ("Медовый", "Медовая", "Медовое"),
    ("Лунный", "Лунная", "Лунное"),
    ("Ветреный", "Ветреная", "Ветреное"),
    ("Седой", "Седая", "Седое"),
    ("Хрустальный", "Хрустальная", "Хрустальное"),
)
NATURE = {
    "forest": ("лес", Gender.MALE),
    "grove": ("роща", Gender.FEMALE),
    "river": ("река", Gender.FEMALE),
    "lake": ("озеро", Gender.NEUTER),
    "swamp": ("болото", Gender.NEUTER),
    "meadow": ("поляна", Gender.FEMALE),
    "field": ("поле", Gender.NEUTER),
    "hill": ("холм", Gender.MALE),
    "mountain": ("гора", Gender.FEMALE),
    "cave": ("пещера", Gender.FEMALE),
    "bridge": ("мост", Gender.MALE),
    "garden": ("сад", Gender.MALE),
}
SETTLEMENTS = {"village": ("деревня", "ка"), "hamlet": ("село", "о")}
SURNAME_ENDINGS = ("ов", "ев", "ин", "ын")
GENDER_FORM = {Gender.MALE: 0, Gender.FEMALE: 1, Gender.NEUTER: 2}
PlaceKind = Literal["any", "forest", "grove", "river", "lake", "swamp", "meadow", "field", "hill", "mountain", "cave", "bridge", "garden", "village", "hamlet"]


@dataclass(frozen=True)
class NameSuggestion:
    name: str
    gender: Gender
    id: str
    full_name: str


@dataclass(frozen=True)
class PlaceSuggestion:
    name: str
    kind: str
    id: str


def ensure_seed(project: StoryProject) -> StoryProject:
    stored = read_meta(project).get("faker_seed")
    if project.faker_seed is not None:
        seed = project.faker_seed
    elif isinstance(stored, int) and not isinstance(stored, bool):
        seed = stored
    else:
        seed = secrets.randbelow(2**31)
    if stored != seed:
        update_meta(project, faker_seed=seed)
    return replace(project, faker_seed=seed)


def _faker(seed: int, stream: str) -> Faker:
    fake = Faker(LOCALE)
    # A string seed goes through sha512 in random.seed, so streams are stable across processes.
    fake.seed_instance(f"{seed}:{stream}")
    return fake


def character_names(seed: int, count: int, gender: Gender | None = None, adult: bool = False, start: int = 0) -> list[NameSuggestion]:
    if gender is Gender.NEUTER:
        raise ValueError("Faker names exist only for male and female characters")
    fake = _faker(seed, f"characters:{gender.value if gender else 'any'}:{'adult' if adult else 'child'}")
    found: list[NameSuggestion] = []
    prefixes: set[str] = set()
    for _ in range(MAX_ATTEMPTS):
        if len(found) >= start + count:
            break
        picked = gender or (Gender.FEMALE if fake.random.random() < 0.5 else Gender.MALE)
        female = picked is Gender.FEMALE
        first = fake.first_name_female() if female else fake.first_name_male()
        patronymic = (fake.middle_name_female() if female else fake.middle_name_male()) if adult else ""
        if first[:3] in prefixes:
            continue
        prefixes.add(first[:3])
        found.append(NameSuggestion(first, picked, slug_id(first), f"{first} {patronymic}".strip()))
    return found[start:]


def _place_name(fake: Faker, kind: str) -> str:
    if kind in SETTLEMENTS:
        noun, suffix = SETTLEMENTS[kind]
        surname = ""
        while not surname.endswith(SURNAME_ENDINGS):
            surname = fake.last_name_male()
        return f"{noun} {surname}{suffix}"
    noun, gender = NATURE[kind]
    return f"{fake.random_element(ADJECTIVES)[GENDER_FORM[gender]]} {noun}"


def place_names(seed: int, count: int, kind: PlaceKind = "any", start: int = 0) -> list[PlaceSuggestion]:
    kinds = (*NATURE, *SETTLEMENTS)
    if kind != "any" and kind not in kinds:
        raise ValueError(f"unknown place kind {kind!r}; use one of: any, {', '.join(kinds)}")
    fake = _faker(seed, f"places:{kind}")
    found: list[PlaceSuggestion] = []
    seen: set[str] = set()
    for _ in range(MAX_ATTEMPTS):
        if len(found) >= start + count:
            break
        picked = fake.random_element(kinds) if kind == "any" else kind
        name = _place_name(fake, picked)
        if name not in seen:
            seen.add(name)
            found.append(PlaceSuggestion(name, picked, slug_id(name)))
    return found[start:]


def _seed(state: RunState) -> int:
    if state.project.faker_seed is None:
        state.project = ensure_seed(state.project)
    return state.project.faker_seed


def _clamp(count: int) -> int:
    return max(1, min(MAX_SUGGESTIONS, int(count)))


@register_tool("suggest_names")
def _suggest_names(state: RunState) -> BaseTool:
    cursor: dict[tuple[str, bool], int] = {}

    def suggest_names(count: int = 5, gender: Literal["any", "male", "female"] = "any", adult: bool = False) -> str:
        key = (gender, adult)
        start = cursor.get(key, 0)
        names = character_names(_seed(state), _clamp(count), None if gender == "any" else Gender(gender), adult, start)
        cursor[key] = start + len(names)
        rows = [f"{n.name} | {n.gender.value} | {n.id} | {n.full_name}" for n in names]
        return "\n".join(["name | gender | id | full name", *rows])

    return make_tool(
        "suggest_names",
        "Seeded Russian first names for characters, from Faker ru_RU. Pick names from this list instead of inventing them. "
        "gender: any, male or female; adult=true adds a patronymic to the full name. Each call returns new names.",
        suggest_names,
    )


@register_tool("suggest_place_names")
def _suggest_place_names(state: RunState) -> BaseTool:
    cursor: dict[str, int] = {}

    def suggest_place_names(count: int = 5, kind: PlaceKind = "any") -> str:
        start = cursor.get(kind, 0)
        places = place_names(_seed(state), _clamp(count), kind, start)
        cursor[kind] = start + len(places)
        return "\n".join(["name | kind | id", *(f"{p.name} | {p.kind} | {p.id}" for p in places)])

    return make_tool(
        "suggest_place_names",
        "Seeded fairy-tale place names (forest, river, village and more). Pick from this list instead of inventing names. "
        "Each call returns new names.",
        suggest_place_names,
    )
