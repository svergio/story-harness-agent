"""
Запуск ревьювера на паре файлов: ТЗ (промпт) + сказка.
Только контекст «Ревью и валидация», без генерации.

Пример:
  python3 run_review.py --tz "../Промт сказки — Третье чистое желание.md" --story "../Третье чистое желание.md"
  python3 run_review.py --tz "..." --story "..." --metrics-only   # без LLM: только метрики и структура
"""
import argparse
import re
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(_ROOT / "src"))

from qwen_skazki.review import validate_reading, wpm_for_age


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Ревью пары ТЗ + сказка (только модуль ревью)")
    p.add_argument("--tz", required=True, help="Путь к файлу с ТЗ (промпт)")
    p.add_argument("--story", required=True, help="Путь к файлу со сказкой")
    p.add_argument("--metrics-only", action="store_true", help="Без LLM: только метрики чтения и проверка структуры")
    p.add_argument("--model", default="Qwen/Qwen2.5-7B-Instruct")
    p.add_argument("--load-in-4bit", action="store_true", help="Загрузка в 4-bit (для 14B на 18 GB)")
    p.add_argument("--age", type=int, default=9)
    p.add_argument("--min-score", type=int, default=7)
    p.add_argument("--min-words", type=int, default=800)
    p.add_argument("--reading-min-minutes", type=float, default=None)
    p.add_argument("--reading-max-minutes", type=float, default=None)
    p.add_argument("--trust-remote-code", action="store_true")
    return p.parse_args()


def _structure_issues(story: str) -> list[str]:
    lowered = (story or "").lower()
    issues = []
    if "пролог" not in lowered:
        issues.append("Нет явного пролога.")
    if "эпилог" not in lowered:
        issues.append("Нет явного эпилога.")
    if "глава" not in lowered:
        issues.append("Нет глав с подзаголовками.")
    if re.search(r"\b(ai|ии|модель|chatgpt|transformers)\b", lowered):
        issues.append("Есть упоминания ИИ/модели.")
    return issues


def main() -> None:
    args = _parse_args()

    tz_path = Path(args.tz)
    story_path = Path(args.story)
    if not tz_path.is_file():
        raise SystemExit(f"Файл ТЗ не найден: {tz_path}")
    if not story_path.is_file():
        raise SystemExit(f"Файл сказки не найден: {story_path}")

    story = story_path.read_text(encoding="utf-8").strip()

    if args.metrics_only:
        validation = validate_reading(
            story,
            min_words=args.min_words,
            target_reading_minutes_min=args.reading_min_minutes,
            target_reading_minutes_max=args.reading_max_minutes,
            age=args.age,
            words_per_minute=wpm_for_age(args.age),
        )
        m = validation.metrics
        struct = _structure_issues(story)
        print("word_count:", m.word_count)
        print("reading_time_minutes:", m.reading_time_minutes)
        print("sentence_count:", m.sentence_count)
        print("validation_passed:", validation.passed)
        print("validation_issues:", validation.issues)
        print("structure_issues:", struct)
        return

    try:
        import torch
    except ModuleNotFoundError as e:
        raise SystemExit(
            "Не найдены зависимости. Установите: pip install -r requirements.txt"
        ) from e

    from qwen_skazki.infrastructure import load_llm
    from qwen_skazki.review import review_draft

    tz_prompt = tz_path.read_text(encoding="utf-8").strip()
    llm = load_llm(
        args.model,
        trust_remote_code=args.trust_remote_code,
        load_in_4bit=args.load_in_4bit,
    )
    result = review_draft(
        llm,
        story=story,
        age=args.age,
        tz_prompt=tz_prompt,
        min_score=args.min_score,
        min_words=args.min_words,
        target_reading_minutes_min=args.reading_min_minutes,
        target_reading_minutes_max=args.reading_max_minutes,
    )

    print("score:", result.score)
    print("pass:", result.pass_ok)
    print("word_count:", result.word_count)
    print("reading_time_minutes:", result.reading_time_minutes)
    print("reasons:", result.reasons)
    print("feedback:", result.feedback)


if __name__ == "__main__":
    main()
