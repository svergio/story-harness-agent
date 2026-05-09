from __future__ import annotations

import json
import re
from typing import Optional, Tuple

from qwen_skazki.infrastructure.llm import Llm, chat_generate_text
from qwen_skazki.review.value_objects import ReviewResult
from qwen_skazki.review.reading_metrics_service import word_count
from qwen_skazki.utils.text_utils import extract_json_block, truncate_text

SCRIPT_REVIEW_MAX_CHARS = 8000
SCRIPT_REVIEW_HEAD = 4000
SCRIPT_REVIEW_TAIL = 3000


def _truncate_script_for_review(
    script: str,
    max_chars: Optional[int] = None,
    head: Optional[int] = None,
    tail: Optional[int] = None,
) -> str:
    max_c = max_chars if max_chars is not None else SCRIPT_REVIEW_MAX_CHARS
    head_c = head if head is not None else SCRIPT_REVIEW_HEAD
    tail_c = tail if tail is not None else SCRIPT_REVIEW_TAIL
    return truncate_text(script, max_c, head_c, tail_c)


def _script_heuristics(
    script: str,
    min_words_script: int = 400,
) -> Tuple[int, str]:
    t = (script or "").strip()
    if not t:
        return 0, "Пустой сценарий."

    points = 10
    problems = []

    wc = word_count(t)
    if wc < min_words_script:
        points -= 2
        problems.append(f"Слов в сценарии меньше минимума: {wc} < {min_words_script}.")

    lowered = t.lower()
    structure_pattern = re.compile(
        r"(пролог|глава|часть|сцена|акт|раздел)\s*\d*"
    )
    has_structure = bool(structure_pattern.search(lowered))
    if not has_structure:
        points -= 1
        problems.append("Нет явной структуры (пролог/глава/часть/сцена).")
    has_dialogue_or_replica = bool(re.search(r"[—\-]\s*[^\n]+", t)) or bool(
        re.search(r"[«\"'][^»\"']+[»\"']", t)
    )
    if not has_dialogue_or_replica:
        problems.append("Нет реплик или диалогов (формат «— Текст» или в кавычках).")

    cjk = re.findall(r"[\u4e00-\u9fff\u3040-\u309f\u30a0-\u30ff]", t)
    thai_arabic = re.findall(r"[\u0e00-\u0e7f\u0600-\u06ff]", t)
    if len(cjk) + len(thai_arabic) > 10:
        points -= 3
        problems.append("Текст содержит иероглифы/символы других языков (не русская локализация).")

    points = max(0, min(10, points))
    return points, " ".join(problems).strip()




def review_script(
    llm: Llm,
    *,
    script: str,
    tz_prompt: str,
    age: int,
    min_score: int = 6,
    min_words_script: int = 400,
    max_new_tokens: int = 220,
    temperature: float = 0.2,
    top_p: float = 0.9,
    repetition_penalty: float = 1.05,
    script_review_max_chars: Optional[int] = None,
    script_review_head: Optional[int] = None,
    script_review_tail: Optional[int] = None,
) -> ReviewResult:
    heur_score, heur_problems = _script_heuristics(script, min_words_script=min_words_script)

    system = (
        "Ты — редактор сценариев сказок. Задача: оценить сценарий по ТЗ (соответствие идее ТЗ, связность сюжета, логика, диалоги). "
        "Не требуй от ТЗ/сценария единого шаблона — оценивай содержание и связность. "
        "Ответ — единственный JSON-объект. Язык полей: русский. Запрещено: любой текст до или после JSON."
    )
    script_for_llm = _truncate_script_for_review(
        script,
        max_chars=script_review_max_chars,
        head=script_review_head,
        tail=script_review_tail,
    )
    user = (
        "Оцени сценарий по ТЗ. В ответе только один JSON с полями: \"score\" (0–10), \"pass\" (true/false), \"reasons\", \"feedback\". "
        "Никакого текста вне JSON.\n\n"
        f"Возраст: {age}\n"
        f"Слов в сценарии: {word_count(script)}\n\n"
        "ТЗ:\n"
        f"{tz_prompt}\n\n"
        "Сценарий:\n"
        f"{script_for_llm}\n"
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
            logging.getLogger(__name__).warning(f"Ошибка парсинга JSON в review_script: {e}, raw={raw[:200]}")

    score = max(0, min(10, score))
    pass_ok = score >= min_score
    if heur_problems:
        reasons = (reasons + " " + heur_problems).strip()
        feedback = (feedback + "\n" + heur_problems).strip()

    wc = word_count(script)
    return ReviewResult(
        score=score,
        pass_ok=pass_ok,
        feedback=feedback,
        reasons=reasons,
        word_count=wc,
        reading_time_minutes=wc / 120.0,
    )
