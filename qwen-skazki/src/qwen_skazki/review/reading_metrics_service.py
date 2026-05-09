from __future__ import annotations

import re
from typing import List, Optional

from qwen_skazki.review.value_objects import ReadingMetrics, ReadingValidationResult


def _tokenize_words(text: str) -> List[str]:
    t = (text or "").strip()
    if not t:
        return []
    tokens = re.findall(r"[^\s]+", t)
    return [re.sub(r"^[\W_]+|[\W_]+$", "", w) for w in tokens if re.sub(r"^[\W_]+|[\W_]+$", "", w)]


def _sentence_boundaries(text: str) -> List[int]:
    t = (text or "").strip()
    if not t:
        return []
    boundaries = []
    for m in re.finditer(r"[.!?…]+[\s]*", t):
        boundaries.append(m.end())
    if boundaries and boundaries[-1] < len(t):
        boundaries.append(len(t))
    return boundaries if boundaries else [len(t)]


def word_count(text: str) -> int:
    return len(_tokenize_words(text))


def sentence_count(text: str) -> int:
    t = (text or "").strip()
    if not t:
        return 0
    n = len(_sentence_boundaries(t))
    return max(1, n) if t else 0


def reading_time_minutes(
    text: str,
    words_per_minute: float = 150,
) -> float:
    wc = word_count(text)
    if wc == 0:
        return 0.0
    return round(wc / words_per_minute, 1)


def wpm_for_age(age: int) -> float:
    if age <= 6:
        return 80.0
    if age <= 9:
        return 120.0
    if age <= 12:
        return 150.0
    return 180.0


def compute_metrics(
    text: str,
    words_per_minute: Optional[float] = None,
    age: Optional[int] = None,
) -> ReadingMetrics:
    words = _tokenize_words(text)
    wc = len(words)
    sc = sentence_count(text)
    wpm = words_per_minute
    if wpm is None and age is not None:
        wpm = wpm_for_age(age)
    if wpm is None:
        wpm = 150.0
    rt = round(wc / wpm, 1) if wc else 0.0
    avg_w = round(sum(len(w) for w in words) / wc, 1) if wc else 0.0
    avg_s = round(wc / sc, 1) if sc else 0.0
    return ReadingMetrics(
        word_count=wc,
        sentence_count=sc,
        reading_time_minutes=rt,
        avg_word_length=avg_w,
        avg_sentence_length_words=avg_s,
    )


def validate_reading(
    text: str,
    *,
    min_words: Optional[int] = None,
    max_words: Optional[int] = None,
    target_reading_minutes_min: Optional[float] = None,
    target_reading_minutes_max: Optional[float] = None,
    age: Optional[int] = None,
    words_per_minute: Optional[float] = None,
) -> ReadingValidationResult:
    metrics = compute_metrics(text, words_per_minute=words_per_minute, age=age)
    issues: List[str] = []

    if min_words is not None and metrics.word_count < min_words:
        issues.append(f"Слов меньше минимума: {metrics.word_count} < {min_words}.")
    if max_words is not None and metrics.word_count > max_words:
        issues.append(f"Слов больше максимума: {metrics.word_count} > {max_words}.")

    if target_reading_minutes_min is not None and metrics.reading_time_minutes < target_reading_minutes_min:
        issues.append(
            f"Время чтения меньше целевого: {metrics.reading_time_minutes} мин < {target_reading_minutes_min} мин."
        )
    if target_reading_minutes_max is not None and metrics.reading_time_minutes > target_reading_minutes_max:
        issues.append(
            f"Время чтения больше целевого: {metrics.reading_time_minutes} мин > {target_reading_minutes_max} мин."
        )

    passed = len(issues) == 0
    return ReadingValidationResult(passed=passed, issues=issues, metrics=metrics)
