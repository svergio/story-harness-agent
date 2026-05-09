import argparse
import os
import re
import datetime as dt
import json
import time
import warnings
from pathlib import Path
import sys
from typing import Any, Optional, Tuple

os.environ.setdefault(
    "PYTHONWARNINGS",
    "ignore::UserWarning:multiprocessing.resource_tracker",
)

warnings.filterwarnings(
    "ignore",
    message=".*leaked semaphore.*",
    category=UserWarning,
    module="multiprocessing.resource_tracker",
)
warnings.filterwarnings(
    "ignore",
    message=".*resource_tracker.*semaphore.*",
    category=UserWarning,
)

_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(_ROOT / "src"))

SEP = "=" * 60

OOM_FALLBACK_CHUNKS = (2000, 1500, 1000)
OOM_FALLBACK_TEMP_FACTORS = (1.0, 1.0, 0.85)
OOM_FALLBACK_STORY_TAIL = (800, 600, 450)
OOM_FALLBACK_SCRIPT_TAIL = (700, 500, 300)
OOM_FALLBACK_SCRIPT_FIRST = (1500, 1200, 700)
MAX_OOM_PROFILE_SWITCHES = 3

from qwen_skazki.infrastructure import (
    check_environment,
    get_device_map,
    get_model_limits,
    load_llm,
    release_memory,
    set_progress_log,
    set_oom_retries,
    GenerationOOMError,
)
from qwen_skazki.application.persistence import (
    write_review_script_file,
    write_review_draft_file,
    write_stage_checkpoint,
    write_oom_state,
    clear_oom_state,
)
from qwen_skazki.prompting import (
    PromptSpec,
    formulate_tz_from_request,
    build_prompt_spec_from_theme,
    build_system_prompt,
)
from qwen_skazki.generation import (
    generate_by_tz,
    generate_by_tz_incremental,
    generate_script_by_tz,
    generate_script_by_tz_incremental,
    generate_story_from_script,
    generate_story_from_script_incremental,
    revise_draft_by_feedback,
    revise_draft_by_feedback_incremental,
    revise_script_by_feedback,
)
from qwen_skazki.review import review_draft, review_script


def _timestamp_slug() -> str:
    return dt.datetime.now().strftime("%Y%m%d-%H%M%S")


def _parse_tz_reading_minutes(tz_text: str) -> Tuple[Optional[float], Optional[float]]:
    if not (tz_text or "").strip():
        return None, None
    t = tz_text
    m = re.search(r"(\d+)\s*[-–]\s*(\d+)\s*минут", t, re.IGNORECASE)
    if m:
        return float(m.group(1)), float(m.group(2))
    m = re.search(r"(\d+)\s*минут", t, re.IGNORECASE)
    if m:
        n = float(m.group(1))
        return n, n
    return None, None




def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Генерация сказок с Qwen")
    p.add_argument(
        "--model",
        default="Qwen/Qwen2.5-7B-Instruct",
        help="Модель: HuggingFace id или openai:gpt-4o-mini / openai:gpt-4o (нужен OPENAI_API_KEY)",
    )
    p.add_argument(
        "--request",
        default="",
        help="Человеческий запрос/идея (тема, герои, сеттинг, стиль) на русском",
    )
    p.add_argument(
        "--request-file",
        default="",
        help="Путь к файлу с текстом запроса (приоритет над --request)",
    )
    p.add_argument(
        "--tz-file",
        default="",
        help="Путь к файлу с готовым ТЗ; не вызывать NL2Prompt, использовать ТЗ из файла",
    )
    p.add_argument(
        "--theme",
        default="",
        help="Тема для простого ТЗ без NL2Prompt (если задано вместе с --request, используется --request через NL2Prompt)",
    )
    p.add_argument(
        "--no-nl2prompt",
        action="store_true",
        help="Не вызывать LLM для формулирования ТЗ; собрать ТЗ по --theme (build_prompt_spec_from_theme)",
    )
    p.add_argument("--age", type=int, default=9)
    p.add_argument("--max-new-tokens", type=int, default=4000, help="Макс. токенов для генерации (по умолчанию 4000 для длинных сказок)")
    p.add_argument("--temperature", type=float, default=0.8)
    p.add_argument("--top-p", type=float, default=0.9)
    p.add_argument("--repetition-penalty", type=float, default=1.05)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--out", default="")
    p.add_argument("--max-attempts", type=int, default=3)
    p.add_argument("--story-attempts", type=int, default=0, help="Макс. попыток сказки (генерация+ревью); 0 = авто (2 при сценарии)")
    p.add_argument("--min-score", type=int, default=8, help="Минимальный балл ревью для принятия текста (по умолчанию 8)")
    p.add_argument("--min-words", type=int, default=800, help="Минимум слов для валидации (подсчёт в коде)")
    p.add_argument("--chunk-tokens", type=int, default=2000, help="Макс. токенов за один шаг при пошаговой генерации")
    p.add_argument("--reading-min-minutes", type=float, default=None, help="Минимальное целевое время чтения (мин)")
    p.add_argument("--reading-max-minutes", type=float, default=None, help="Максимальное целевое время чтения (мин)")
    p.add_argument("--trust-remote-code", action="store_true")
    p.add_argument(
        "--load-in-4bit",
        action="store_true",
        help="Загрузить модель в 4-bit (bitsandbytes), ~8-9 GB для 14B на 18 GB RAM",
    )
    p.add_argument(
        "--compile",
        action="store_true",
        help="torch.compile модели для ускорения инференса (PyTorch 2+, первый запуск дольше)",
    )
    p.add_argument("--check", action="store_true", help="Только проверка окружения и инициализация LLM, без генерации")
    p.add_argument("--log", default="", help="Путь к файлу лога (пусто = только консоль)")
    p.add_argument("--skip-script", action="store_true", help="ТЗ -> сразу сказка, без этапа сценария")
    p.add_argument("--max-tz-regen", type=int, default=2, help="Лимит перегенераций ТЗ при двух провалах сценария")
    p.add_argument("--max-script-regen", type=int, default=2, help="Лимит перегенераций сценария при двух провалах сказки")
    p.add_argument("--min-script-words", type=int, default=0, help="Минимум слов сценария (0 = min_words//3)")
    p.add_argument(
        "--script-incremental",
        action="store_true",
        help="Генерировать сценарий батчами (сохранение script_batch_N.md, меньше пиковая память)",
    )
    p.add_argument(
        "--survive-oom",
        action="store_true",
        default=True,
        help="При OOM уменьшать токены и повторять; для локальной модели по умолчанию вкл",
    )
    p.add_argument("--no-survive-oom", action="store_false", dest="survive_oom")
    return p.parse_args()


class _ConsoleLog:
    def __init__(self, log_path: Optional[str] = None):
        self._file = None
        if log_path:
            p = Path(log_path).expanduser().resolve()
            p.parent.mkdir(parents=True, exist_ok=True)
            self._file = open(p, "a", encoding="utf-8")

    def _ts(self) -> str:
        return dt.datetime.now().strftime("%H:%M:%S")

    def __call__(self, msg: str, ts: bool = True) -> None:
        line = f"[{self._ts()}] {msg}" if ts else msg
        print(line, flush=True)
        if self._file:
            self._file.write(line + "\n")
            self._file.flush()

    def section(self, title: str) -> None:
        self(SEP, ts=False)
        self(title, ts=True)
        self(SEP, ts=False)

    def close(self) -> None:
        if self._file:
            self._file.close()
            self._file = None


def main() -> None:
    args = _parse_args()
    
    if args.skip_script and args.script_incremental:
        raise SystemExit("Ошибка: --skip-script и --script-incremental несовместимы")
    if args.skip_script and args.max_tz_regen > 0:
        raise SystemExit("Ошибка: --skip-script и --max-tz-regen несовместимы (перегенерация ТЗ только при этапе сценария)")
    if args.skip_script and args.max_script_regen > 0:
        raise SystemExit("Ошибка: --skip-script и --max-script-regen несовместимы (перегенерация сценария только при этапе сказки)")

    limits = get_model_limits(args.model)
    args.max_new_tokens = min(args.max_new_tokens, limits.max_output_tokens)
    args.chunk_tokens = min(args.chunk_tokens, limits.max_output_tokens)
    review_max_chars = limits.effective_review_max_chars()
    script_review_max_chars = limits.effective_script_review_max_chars()
    revise_max_chars = limits.effective_revise_max_chars()

    log_path = (args.log or "").strip()
    log = _ConsoleLog(log_path if log_path else None)
    set_progress_log(log)
    if log_path:
        log(f"Лог: {log_path}")

    log.section("Окружение")
    t0 = time.monotonic()
    model_id_lower = args.model.strip().lower()
    is_api_backend = model_id_lower.startswith("openai:") or model_id_lower.startswith("gemini:") or model_id_lower.startswith("groq:")
    
    if not is_api_backend:
        ok, device_name = check_environment()
        if not ok:
            raise SystemExit(f"Окружение: {device_name}. Установите зависимости: pip install -r requirements.txt")
        log(f"Устройство: {device_name}")

        try:
            import torch
        except ModuleNotFoundError as e:
            raise SystemExit(
                "Не найдены зависимости. Установите их командой: pip install -r requirements.txt"
            ) from e

        torch.manual_seed(args.seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(args.seed)
    else:
        log(f"API backend: {model_id_lower.split(':')[0]}")

    log("Инициализация LLM...")
    try:
        llm = load_llm(
            args.model,
            trust_remote_code=args.trust_remote_code,
            load_in_4bit=args.load_in_4bit,
            compile_model=args.compile,
        )
        if model_id_lower.startswith("openai:"):
            backend = "openai"
        elif model_id_lower.startswith("gemini:"):
            backend = "gemini"
        elif model_id_lower.startswith("groq:"):
            backend = "groq"
        elif args.load_in_4bit:
            backend = f"{get_device_map()}+4bit"
        else:
            backend = get_device_map()
        if args.compile:
            backend = f"{backend}+compile"
        log(f"LLM готов (backend={backend}), {time.monotonic() - t0:.1f} с")
        if args.survive_oom and not is_api_backend:
            set_oom_retries(3)
        else:
            set_oom_retries(0)
    except Exception as e:
        raise SystemExit(f"Инициализация LLM не удалась: {e}") from e

    if args.check:
        log("Режим --check: генерация не запускается.")
        log.close()
        return

    project_slug = _timestamp_slug()
    if args.out:
        out_path = Path(args.out)
    else:
        out_path = Path("stories") / project_slug / "story.md"
    project_dir = out_path.parent
    gen_dir = project_dir / "генерация"
    project_dir.mkdir(parents=True, exist_ok=True)
    gen_dir.mkdir(parents=True, exist_ok=True)

    log.section("ТЗ")
    request = (args.request or args.theme or "").strip()
    if (args.request_file or "").strip():
        rf = Path(args.request_file.strip()).expanduser().resolve()
        if rf.is_file():
            request = rf.read_text(encoding="utf-8").strip()
            log(f"Запрос из файла: {rf.name}")
        else:
            raise SystemExit(f"Файл запроса не найден: {rf}")
    theme = (args.theme or "").strip()
    (gen_dir / "request.txt").write_text(request or "(тема/запрос не задан)", encoding="utf-8")

    t_tz = time.monotonic()
    if (args.tz_file or "").strip():
        tz_path = Path(args.tz_file.strip()).expanduser().resolve()
        if not tz_path.is_file():
            raise SystemExit(f"Файл ТЗ не найден: {tz_path}")
        spec = PromptSpec(
            system_prompt=build_system_prompt(args.age),
            user_prompt=tz_path.read_text(encoding="utf-8").strip(),
        )
        log(f"ТЗ из файла: {tz_path.name}")
    elif args.no_nl2prompt or (not request and theme):
        spec = build_prompt_spec_from_theme(theme or "волшебная долина, река времени и три желания", args.age)
        log("ТЗ по теме (без NL2Prompt)")
    else:
        log("Формулировка ТЗ (NL2Prompt)...")
        log("  вызов модели (ожидание 1–3 мин)...")
        spec = formulate_tz_from_request(
            llm,
            request=request or "волшебная долина, река времени и три желания",
            age=args.age,
        )
        log(f"ТЗ готово, {time.monotonic() - t_tz:.1f} с")
    (gen_dir / "tz.md").write_text(spec.user_prompt, encoding="utf-8")
    log("Освобождение памяти после ТЗ")
    release_memory()

    reading_min = args.reading_min_minutes
    reading_max = args.reading_max_minutes
    min_words = args.min_words
    tz_min, tz_max = _parse_tz_reading_minutes(spec.user_prompt)
    if tz_min is not None and reading_min is None:
        reading_min = tz_min
    if tz_max is not None and reading_max is None:
        reading_max = tz_max
    if reading_min is not None and reading_min >= 20:
        wpm_default = 120.0
        required_words = int(reading_min * wpm_default)
        if min_words < required_words:
            min_words = required_words
    log(f"Ревью: min_words={min_words}, reading_min={reading_min}, reading_max={reading_max}")

    min_script_words = args.min_script_words if args.min_script_words > 0 else max(400, min_words // 3)
    script_max_tokens = min(2500, args.max_new_tokens * 2)

    story = ""
    script = ""
    last_review = None
    script_review_result = None
    attempts_used = 0
    max_attempts = max(1, args.max_attempts)
    use_incremental = min_words >= 2000
    run_story_stage = args.skip_script

    if not args.skip_script:
        log.section("Сценарий")
        for tz_regen in range(args.max_tz_regen + 1):
            if tz_regen > 0:
                log("Перегенерация ТЗ...")
                log("  вызов модели...")
                spec = formulate_tz_from_request(
                    llm,
                    request=request or "волшебная долина, река времени и три желания",
                    age=args.age,
                )
                log("ТЗ перегенерировано")
                (gen_dir / "tz.md").write_text(spec.user_prompt, encoding="utf-8")
                log("Освобождение памяти после перегенерации ТЗ")
                release_memory()
            script_review_result = None
            for script_attempt in (1, 2):
                t_script = time.monotonic()
                if script_attempt == 1:
                    log(f"[{script_attempt}/2] Генерация сценария...")
                    log("  вызов модели...")
                    if args.script_incremental:
                        def on_script_chunk(n: int, chunk_text: str, total_words: int, full_script: str = "") -> None:
                            log(f"  фрагмент сценария {n}, слов: {total_words}")
                            (gen_dir / f"script_batch_{n:03d}.md").write_text(chunk_text, encoding="utf-8")
                            if full_script:
                                (gen_dir / "script.md").write_text(full_script, encoding="utf-8")
                            log(f"Освобождение памяти после батча сценария {n}")
                            release_memory()
                        script = ""
                        for profile_idx in range(len(OOM_FALLBACK_CHUNKS)):
                            chunk_tok = min(OOM_FALLBACK_CHUNKS[profile_idx], script_max_tokens)
                            temp_f = OOM_FALLBACK_TEMP_FACTORS[profile_idx]
                            write_stage_checkpoint(gen_dir, "script", profile_idx, script_attempt)
                            try:
                                script = generate_script_by_tz_incremental(
                                    llm,
                                    system_prompt=spec.system_prompt,
                                    user_prompt=spec.user_prompt,
                                    min_words=min_script_words,
                                    chunk_max_tokens=chunk_tok,
                                    temperature=args.temperature * temp_f,
                                    top_p=args.top_p,
                                    repetition_penalty=args.repetition_penalty,
                                    on_chunk=on_script_chunk,
                                )
                                clear_oom_state(gen_dir)
                                break
                            except GenerationOOMError:
                                write_oom_state(gen_dir, "script", profile_idx, chunk_tok)
                                if profile_idx + 1 >= len(OOM_FALLBACK_CHUNKS):
                                    raise
                                log("OOM на этапе сценария, переход на профиль с меньшим числом токенов")
                                release_memory()
                    else:
                        script = generate_script_by_tz(
                            llm,
                            system_prompt=spec.system_prompt,
                            user_prompt=spec.user_prompt,
                            max_new_tokens=script_max_tokens,
                            temperature=args.temperature,
                            top_p=args.top_p,
                            repetition_penalty=args.repetition_penalty,
                        )
                else:
                    log(f"[{script_attempt}/2] Ревизия сценария...")
                    log("  вызов модели...")
                    script = revise_script_by_feedback(
                        llm,
                        system_prompt=spec.system_prompt,
                        user_prompt=spec.user_prompt,
                        previous_script=script,
                        feedback=script_review_result.feedback if script_review_result else "",
                        max_new_tokens=script_max_tokens,
                        temperature=max(0.2, min(0.8, args.temperature)),
                        top_p=args.top_p,
                        repetition_penalty=args.repetition_penalty,
                        revise_max_chars=revise_max_chars,
                    )
                log(f"  сценарий: {time.monotonic() - t_script:.1f} с, слов: {len(script.split())}")
                (gen_dir / "script.md").write_text(script, encoding="utf-8")
                (gen_dir / f"script_r{tz_regen + 1}_a{script_attempt}.md").write_text(script, encoding="utf-8")
                t_rev = time.monotonic()
                log("Ревью сценария (review_script)...")
                script_review_result = review_script(
                    llm,
                    script=script,
                    tz_prompt=spec.user_prompt,
                    age=args.age,
                    min_score=6,
                    min_words_script=min_script_words,
                    script_review_max_chars=script_review_max_chars,
                )
                log(f"  ревью сценария: {time.monotonic() - t_rev:.1f} с")
                log(f"  балл: {script_review_result.score}, проход: {'да' if script_review_result.pass_ok else 'нет'}")
                write_review_script_file(gen_dir, script_review_result)
                log("Освобождение памяти после ревью сценария")
                release_memory()
                if script_review_result.pass_ok:
                    break
                if script_attempt == 1 and script_review_result.reasons:
                    fb = (script_review_result.reasons or "")[:150] + ("..." if len(script_review_result.reasons or "") > 150 else "")
                    log(f"  причины: {fb}")
            if script_review_result and script_review_result.pass_ok:
                break
        run_story_stage = args.skip_script or (script_review_result is not None and script_review_result.pass_ok)
        if not run_story_stage:
            log.section("Сказка по сценарию")
            log("Сценарий не прошёл ревью. Этап сказки пропущен.")
            if not args.skip_script and args.max_tz_regen == 0:
                log("Перегенерация ТЗ не выполнялась (max_tz_regen=0).")

    if run_story_stage:
        if not args.skip_script:
            log.section("Сказка по сценарию")
        for script_regen in range(args.max_script_regen + 1) if not args.skip_script else (0,):
            if args.skip_script and script_regen == 0:
                log.section("Сказка")
            if not args.skip_script and script_regen > 0:
                log("Перегенерация сценария...")
                log("  вызов модели...")
                script = generate_script_by_tz(
                    llm,
                    system_prompt=spec.system_prompt,
                    user_prompt=spec.user_prompt,
                    max_new_tokens=script_max_tokens,
                    temperature=args.temperature,
                    top_p=args.top_p,
                    repetition_penalty=args.repetition_penalty,
                )
                log("Сценарий перегенерирован")
                (gen_dir / "script.md").write_text(script, encoding="utf-8")
                (gen_dir / f"script_r{script_regen + 1}_a1.md").write_text(script, encoding="utf-8")

            story_attempts_max = (
                args.story_attempts if args.story_attempts > 0 else (max_attempts if args.skip_script else 2)
            )
            last_review = None
            for attempt in range(1, story_attempts_max + 1):
                attempts_used = attempt
                t_attempt = time.monotonic()
                label = "Генерация" if (attempt == 1 or not last_review) else "Ревизия"
                log(f"[{attempt}/{story_attempts_max}] {label}...")
                log("  вызов модели (генерация текста 2–5 мин)...")
                if attempt == 1 or not last_review:
                    if not args.skip_script and script:

                        def on_story_from_script_chunk(n: int, chunk_text: str, total_words: int, full_story: Optional[str] = None) -> None:
                            log(f"  фрагмент {n}, слов: {total_words}")
                            (gen_dir / f"story_batch_{n:03d}.md").write_text(chunk_text, encoding="utf-8")
                            if full_story is not None:
                                (gen_dir / "story_draft.md").write_text(full_story, encoding="utf-8")
                            log("Освобождение памяти после батча сказки по сценарию")
                            release_memory()

                        story = ""
                        for profile_idx in range(len(OOM_FALLBACK_CHUNKS)):
                            if is_api_backend and profile_idx == 0:
                                chunk_tok = args.chunk_tokens
                            else:
                                chunk_tok = min(OOM_FALLBACK_CHUNKS[profile_idx], args.chunk_tokens)
                            temp_f = OOM_FALLBACK_TEMP_FACTORS[profile_idx]
                            kw = {}
                            if profile_idx < len(OOM_FALLBACK_STORY_TAIL):
                                kw["story_tail_words"] = OOM_FALLBACK_STORY_TAIL[profile_idx]
                            if profile_idx < len(OOM_FALLBACK_SCRIPT_TAIL):
                                kw["script_tail_words"] = OOM_FALLBACK_SCRIPT_TAIL[profile_idx]
                            if profile_idx < len(OOM_FALLBACK_SCRIPT_FIRST):
                                kw["script_max_words_first"] = OOM_FALLBACK_SCRIPT_FIRST[profile_idx]
                            write_stage_checkpoint(gen_dir, "story_from_script", profile_idx, attempt)
                            try:
                                story = generate_story_from_script_incremental(
                                    llm,
                                    script=script,
                                    tz_prompt=spec.user_prompt,
                                    system_prompt=spec.system_prompt,
                                    min_words=min_words,
                                    chunk_max_tokens=chunk_tok,
                                    temperature=args.temperature * temp_f,
                                    top_p=args.top_p,
                                    repetition_penalty=args.repetition_penalty,
                                    on_chunk=on_story_from_script_chunk,
                                    **kw,
                                )
                                clear_oom_state(gen_dir)
                                break
                            except GenerationOOMError:
                                write_oom_state(gen_dir, "story_from_script", profile_idx, chunk_tok, **kw)
                                if profile_idx + 1 >= len(OOM_FALLBACK_CHUNKS):
                                    raise
                                log("OOM на этапе сказки по сценарию, переход на профиль с меньшим числом токенов")
                                release_memory()
                    elif use_incremental:

                        def on_chunk(n: int, chunk_text: str, total_words: int, full_story: Optional[str] = None) -> None:
                            log(f"  фрагмент {n}, слов: {total_words}")
                            (gen_dir / f"story_batch_{n:03d}.md").write_text(chunk_text, encoding="utf-8")
                            if full_story is not None:
                                (gen_dir / "story_draft.md").write_text(full_story, encoding="utf-8")
                            log(f"Освобождение памяти после батча сказки {n}")
                            release_memory()

                        story = generate_by_tz_incremental(
                            llm,
                            system_prompt=spec.system_prompt,
                            user_prompt=spec.user_prompt,
                            min_words=min_words,
                            chunk_max_tokens=args.chunk_tokens,
                            temperature=args.temperature,
                            top_p=args.top_p,
                            repetition_penalty=args.repetition_penalty,
                            on_chunk=on_chunk,
                        )
                    else:
                        story = generate_by_tz(
                            llm,
                            system_prompt=spec.system_prompt,
                            user_prompt=spec.user_prompt,
                            max_new_tokens=args.max_new_tokens,
                            temperature=args.temperature,
                            top_p=args.top_p,
                            repetition_penalty=args.repetition_penalty,
                        )
                else:
                    if use_incremental:

                        def on_revise_chunk(n: int, chunk_text: str, total_words: int, full_story: Optional[str] = None) -> None:
                            log(f"  ревизия фрагмент {n}, слов: {total_words}")
                            (gen_dir / f"story_revise_batch_{n:03d}.md").write_text(chunk_text, encoding="utf-8")
                            if full_story is not None:
                                (gen_dir / "story_draft.md").write_text(full_story, encoding="utf-8")
                            log(f"Освобождение памяти после батча сказки {n}")
                            release_memory()

                        story = revise_draft_by_feedback_incremental(
                            llm,
                            system_prompt=spec.system_prompt,
                            user_prompt=spec.user_prompt,
                            previous_story=story,
                            feedback=last_review.feedback,
                            min_words=min_words,
                            chunk_max_tokens=args.chunk_tokens,
                            temperature=max(0.2, min(0.8, args.temperature)),
                            top_p=args.top_p,
                            repetition_penalty=args.repetition_penalty,
                            on_chunk=on_revise_chunk,
                            revise_max_chars=revise_max_chars,
                        )
                    else:
                        story = revise_draft_by_feedback(
                            llm,
                            system_prompt=spec.system_prompt,
                            user_prompt=spec.user_prompt,
                            previous_story=story,
                            feedback=last_review.feedback,
                            max_new_tokens=args.max_new_tokens,
                            temperature=max(0.2, min(0.8, args.temperature)),
                            top_p=args.top_p,
                            repetition_penalty=args.repetition_penalty,
                            revise_max_chars=revise_max_chars,
                        )
                (gen_dir / "story_draft.md").write_text(story, encoding="utf-8")
                (gen_dir / f"story_r{script_regen + 1}_a{attempt}.md").write_text(story, encoding="utf-8")
                log(f"  генерация: {time.monotonic() - t_attempt:.1f} с, слов: {len(story.split())}")

                t_review = time.monotonic()
                log("Ревью сказки (review_draft)...")
                log("  вызов модели для ревью...")
                last_review = review_draft(
                    llm,
                    story=story,
                    age=args.age,
                    tz_prompt=spec.user_prompt,
                    min_score=args.min_score,
                    min_words=min_words,
                    target_reading_minutes_min=reading_min,
                    target_reading_minutes_max=reading_max,
                    review_max_chars=review_max_chars,
                )
                log(f"  ревью сказки: {time.monotonic() - t_review:.1f} с")
                log(f"  балл: {last_review.score}, проход: {'да' if last_review.pass_ok else 'нет'}, слов: {last_review.word_count}, чтение: {last_review.reading_time_minutes} мин")
                write_review_draft_file(gen_dir, last_review)
                log("Освобождение памяти после ревью сказки")
                release_memory()
                if not last_review.pass_ok and last_review.reasons:
                    fb = (last_review.reasons or "")[:200] + ("..." if len(last_review.reasons or "") > 200 else "")
                    log(f"  причины: {fb}")
                if last_review.pass_ok:
                    break
            if last_review and last_review.pass_ok:
                break

    if story.strip():
        out_path.write_text(story.strip() + "\n", encoding="utf-8")
    elif not args.skip_script and script_review_result is not None and not script_review_result.pass_ok:
        out_path.write_text("Сказка не сгенерирована: сценарий не прошёл ревью.\n", encoding="utf-8")
    else:
        out_path.write_text("\n", encoding="utf-8")

    meta = {
        "model": args.model,
        "age": args.age,
        "request": request,
        "tz_prompt": spec.user_prompt,
        "max_new_tokens": args.max_new_tokens,
        "temperature": args.temperature,
        "top_p": args.top_p,
        "repetition_penalty": args.repetition_penalty,
        "seed": args.seed,
        "attempts_used": attempts_used,
        "max_attempts": max_attempts,
        "min_score": args.min_score,
        "review": (
            {
                "score": last_review.score,
                "pass": last_review.pass_ok,
                "reasons": last_review.reasons,
                "feedback": last_review.feedback,
                "word_count": last_review.word_count,
                "reading_time_minutes": last_review.reading_time_minutes,
            }
            if last_review
            else None
        ),
        "script_review": (
            {
                "score": script_review_result.score,
                "pass": script_review_result.pass_ok,
                "reasons": script_review_result.reasons,
                "feedback": script_review_result.feedback,
                "word_count": script_review_result.word_count,
                "reading_time_minutes": script_review_result.reading_time_minutes,
            }
            if script_review_result is not None
            else None
        ),
        "out": str(out_path),
    }
    (out_path.with_suffix(out_path.suffix + ".meta.json")).write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    total_sec = time.monotonic() - t0
    log.section("Готово")
    log(f"Файл: {out_path}")
    log(f"Попыток: {attempts_used}/{max_attempts}, время: {total_sec:.0f} с")
    log("Освобождение памяти перед выходом")
    release_memory()
    log.close()


if __name__ == "__main__":
    main()
