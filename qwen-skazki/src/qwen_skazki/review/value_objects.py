from __future__ import annotations

from dataclasses import dataclass
from typing import List


@dataclass(frozen=True)
class ReadingMetrics:
    word_count: int
    sentence_count: int
    reading_time_minutes: float
    avg_word_length: float
    avg_sentence_length_words: float


@dataclass(frozen=True)
class ReadingValidationResult:
    passed: bool
    issues: List[str]
    metrics: ReadingMetrics


@dataclass(frozen=True)
class ReviewResult:
    score: int
    pass_ok: bool
    feedback: str
    reasons: str
    word_count: int = 0
    reading_time_minutes: float = 0.0
