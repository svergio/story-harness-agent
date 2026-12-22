from __future__ import annotations

import json
import re
from typing import Any

THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
THINK_UNCLOSED = re.compile(r"<think>.*", re.DOTALL | re.IGNORECASE)
JSON_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
SENTENCE_END = re.compile(r"[.!?…]+\s*")
EDGE_PUNCT = re.compile(r"^[\W_]+|[\W_]+$")
WORD = re.compile(r"\w+", re.UNICODE)


def strip_think(text: str | None) -> tuple[str, list[str]]:
    s = text or ""
    blocks = THINK_BLOCK.findall(s)
    s = THINK_BLOCK.sub("", s)
    # Truncated generations often leave an opening tag with no close; drop everything after it.
    unclosed = THINK_UNCLOSED.search(s)
    if unclosed:
        blocks.append(unclosed.group(0))
        s = s[: unclosed.start()]
    return s.strip(), blocks


def _first_json(text: str) -> Any | None:
    decoder = json.JSONDecoder()
    for index, char in enumerate(text):
        if char not in "{[":
            continue
        try:
            value, _ = decoder.raw_decode(text, index)
        except json.JSONDecodeError:
            continue
        return value
    return None


def extract_json_block(text: str | None) -> str | None:
    if not text:
        return None
    for fenced in JSON_FENCE.findall(text):
        candidate = fenced.strip()
        if candidate.startswith(("{", "[")):
            return candidate
    match = re.search(r"[\{\[]", text)
    return text[match.start() :] if match else None


def extract_json(text: str | None) -> Any | None:
    cleaned, _ = strip_think(text)
    block = extract_json_block(cleaned)
    if block is None:
        return None
    try:
        return json.loads(block)
    except json.JSONDecodeError:
        return _first_json(block)


def fts_query(text: str | None, max_terms: int = 12) -> str:
    tokens = [t.lower() for t in WORD.findall(text or "") if len(t) > 1][:max_terms]
    # Crude stem for Russian inflection: match by prefix without the last two letters.
    terms = [f'"{t[: max(3, len(t) - 2)]}"*' if len(t) > 4 else f'"{t}"' for t in tokens]
    return " OR ".join(dict.fromkeys(terms))


def words(text: str | None) -> list[str]:
    tokens = (EDGE_PUNCT.sub("", token) for token in (text or "").split())
    return [token for token in tokens if token]


def word_count(text: str | None) -> int:
    return len(words(text))


def sentence_count(text: str | None) -> int:
    t = (text or "").strip()
    if not t:
        return 0
    ends = [m.end() for m in SENTENCE_END.finditer(t)]
    if not ends or ends[-1] < len(t):
        ends.append(len(t))
    return len(ends)


def wpm_for_age(age: int) -> float:
    if age <= 6:
        return 80.0
    if age <= 9:
        return 120.0
    if age <= 12:
        return 150.0
    return 180.0


def reading_time_minutes(
    text: str | None,
    words_per_minute: float | None = None,
    age: int | None = None,
) -> float:
    wpm = words_per_minute or (wpm_for_age(age) if age is not None else 150.0)
    count = word_count(text)
    return round(count / wpm, 1) if count else 0.0
