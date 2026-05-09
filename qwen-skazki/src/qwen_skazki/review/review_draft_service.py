from __future__ import annotations

import json
import re
from typing import Optional, Tuple

from qwen_skazki.infrastructure.llm import Llm, chat_generate_text
from qwen_skazki.review.value_objects import ReviewResult, ReadingValidationResult
from qwen_skazki.review.reading_metrics_service import validate_reading, wpm_for_age, word_count
from qwen_skazki.utils.text_utils import extract_json_block, truncate_text

REVIEW_MAX_CHARS = 12000
REVIEW_HEAD_CHARS = 5000
REVIEW_TAIL_CHARS = 4000


def _truncate_for_review(
    story: str,
    max_chars: Optional[int] = None,
    head_chars: Optional[int] = None,
    tail_chars: Optional[int] = None,
) -> str:
    s = (story or "").strip()
    max_c = max_chars if max_chars is not None else REVIEW_MAX_CHARS
    head_c = head_chars if head_chars is not None else REVIEW_HEAD_CHARS
    tail_c = tail_chars if tail_chars is not None else REVIEW_TAIL_CHARS
    if len(s) <= max_c:
        return s
    head = s[:head_c].rstrip()
    tail = s[-tail_c:].lstrip()
    omitted = word_count(s) - word_count(head) - word_count(tail)
    return truncate_text(s, max_c, head_c, tail_c, f"[... опущено для ревью ~{omitted} слов ...]")


def _quick_heuristics(
    story: str,
    age: int = 9,
    min_words: Optional[int] = 800,
    target_reading_minutes_min: Optional[float] = None,
    target_reading_minutes_max: Optional[float] = None,
) -> Tuple[int, str, Optional[ReadingValidationResult]]:
    t = (story or "").strip()
    if not t:
        return 0, "Пустой текст.", None

    points = 10
    problems = []

    validation = validate_reading(
        t,
        min_words=min_words,
        target_reading_minutes_min=target_reading_minutes_min,
        target_reading_minutes_max=target_reading_minutes_max,
        age=age,
        words_per_minute=wpm_for_age(age),
    )
    if not validation.passed:
        problems.extend(validation.issues)
        points -= 3

    lowered = t.lower()
    structure_pattern = re.compile(
        r"(пролог|глава|часть|сцена|акт|раздел|эпилог)\s*\d*"
    )
    has_structure = bool(structure_pattern.search(lowered))
    has_ending = bool(re.search(r"[.!?\u2026]\s*$", t.strip()))
    if not has_structure:
        points -= 1
        problems.append("Нет явной структуры (пролог/глава/часть/сцена/эпилог).")
    elif not has_ending:
        problems.append("Нет явного завершения текста.")

    if re.search(r"\b(ai|ии|модель|chatgpt|transformers)\b", lowered):
        points -= 3
        problems.append("Есть упоминания ИИ/модели.")

    if re.search(
        r"можно улучшить|вот несколько шагов|шаги, которые можно|следующие шаги|что можно улучшить|построение исторических|одобрение и оценка жертв|развивающее действие|глубокий финал",
        lowered,
    ):
        points -= 2
        problems.append("В тексте есть мета-советы/рекомендации вместо сказки.")

    cjk = re.findall(r"[\u4e00-\u9fff\u3040-\u309f\u30a0-\u30ff]", t)
    thai_arabic = re.findall(r"[\u0e00-\u0e7f\u0600-\u06ff]", t)
    if len(cjk) + len(thai_arabic) > 10:
        points -= 3
        problems.append("Текст содержит иероглифы/символы других языков (не русская локализация).")

    points = max(0, min(10, points))
    return points, " ".join(problems).strip(), validation




def review_draft(
    llm: Llm,
    *,
    story: str,
    age: int,
    tz_prompt: str,
    min_score: int = 7,
    min_words: Optional[int] = 800,
    target_reading_minutes_min: Optional[float] = None,
    target_reading_minutes_max: Optional[float] = None,
    max_new_tokens: int = 260,
    temperature: float = 0.2,
    top_p: float = 0.9,
    repetition_penalty: float = 1.05,
    review_max_chars: Optional[int] = None,
    review_head_chars: Optional[int] = None,
    review_tail_chars: Optional[int] = None,
) -> ReviewResult:
    heur_score, heur_problems, validation = _quick_heuristics(
        story,
        age=age,
        min_words=min_words,
        target_reading_minutes_min=target_reading_minutes_min,
        target_reading_minutes_max=target_reading_minutes_max,
    )
    metrics_note = ""
    if validation:
        metrics_note = (
            f"\nФактические метрики (подсчитаны программой): "
            f"слов = {validation.metrics.word_count}, "
            f"время чтения ≈ {validation.metrics.reading_time_minutes} мин.\n\n"
        )

    system = (
        "Ты — литературный редактор сказок. Задача: оценить сказку по ТЗ и метрикам (объём, время чтения). "
        "Ответ — единственный JSON-объект. Язык полей: русский. Запрещено: любой текст до или после JSON."
    )
    story_for_llm = _truncate_for_review(
        story,
        max_chars=review_max_chars,
        head_chars=review_head_chars,
        tail_chars=review_tail_chars,
    )
    user = (
        "Оцени сказку по ТЗ и возрасту. В ответе только один JSON с полями: \"score\", \"pass\", \"reasons\", \"feedback\". "
        "Никакого текста вне JSON.\n\n"
        f"Возраст: {age}\n"
        f"{metrics_note}"
        "ТЗ:\n"
        f"{tz_prompt}\n\n"
        "Сказка:\n"
        f"{story_for_llm}\n"
    )

    raw = chat_generate_text(
        llm,
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        max_new_tokens=max_new_tokens,
        temperature=temperature,
        top_p=top_p,
        repetition_penalty=repetition_penalty,
    )

    score = heur_score
    reasons = heur_problems
    feedback = heur_problems

    js = extract_json_block(raw)
    if js:
        try:
            data = json.loads(js)
            score = int(data.get("score", score))
            reasons = str(data.get("reasons", reasons)).strip()
            feedback = str(data.get("feedback", feedback)).strip()
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning(f"Ошибка парсинга JSON в review_draft: {e}, raw={raw[:200]}")

    score = max(0, min(10, score))
    pass_ok = score >= min_score
    if (
        target_reading_minutes_min is not None
        and validation is not None
        and not validation.passed
        and any("время чтения меньше" in (i or "").lower() for i in validation.issues)
    ):
        pass_ok = False

    if heur_problems:
        reasons = (reasons + " " + heur_problems).strip()
        feedback = (feedback + "\n" + heur_problems).strip()

    wc = validation.metrics.word_count if validation else 0
    rt = validation.metrics.reading_time_minutes if validation else 0.0
    return ReviewResult(
        score=score,
        pass_ok=pass_ok,
        feedback=feedback,
        reasons=reasons,
        word_count=wc,
        reading_time_minutes=rt,
    )
