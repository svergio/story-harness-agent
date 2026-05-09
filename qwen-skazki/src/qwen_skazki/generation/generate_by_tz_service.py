from __future__ import annotations

from typing import Optional

from qwen_skazki.infrastructure.llm import Llm, OpenAILlm, GeminiLlm, GroqLlm, chat_generate_text
from qwen_skazki.review.reading_metrics_service import word_count
from qwen_skazki.utils.text_utils import strip_meta_tail, truncate_text

CONTINUE_CONTEXT_WORDS = 1200
SCRIPT_CONTINUE_CONTEXT_WORDS = 600
STORY_FROM_SCRIPT_CONTINUE_CONTEXT_WORDS = 800
SCRIPT_TAIL_FOR_STORY_WORDS = 700
SCRIPT_MAX_WORDS_FOR_FIRST_STORY = 1500
MAX_CHUNKS = 20
MAX_SCRIPT_CHUNKS = 10
REVISE_MAX_CHARS = 10000
REVISE_HEAD_CHARS = 4000
REVISE_TAIL_CHARS = 3500


def _truncate_for_revise(
    text: str,
    max_chars: Optional[int] = None,
    head_chars: Optional[int] = None,
    tail_chars: Optional[int] = None,
) -> str:
    max_c = max_chars if max_chars is not None else REVISE_MAX_CHARS
    head_c = head_chars if head_chars is not None else REVISE_HEAD_CHARS
    tail_c = tail_chars if tail_chars is not None else REVISE_TAIL_CHARS
    return truncate_text(text, max_c, head_c, tail_c, "[... опущено середина текста ...]")


def _generate_continuation(
    llm: Llm,
    *,
    system_prompt: str,
    user_prompt: str,
    current_story: str,
    chunk_max_tokens: int,
    temperature: float,
    top_p: float,
    repetition_penalty: float,
) -> str:
    words = current_story.split()
    tail = " ".join(words[-CONTINUE_CONTEXT_WORDS:]) if len(words) > CONTINUE_CONTEXT_WORDS else current_story
    user = (
        "Продолжи сказку. Запрещено повторять уже написанное. Выведи только продолжение текста (следующие абзацы/главы), в том же стиле.\n\n"
        "ТЗ (напоминание):\n"
        f"{user_prompt}\n\n"
        "Конец текущего текста (продолжи после него):\n"
        f"{tail}\n\n"
        "Продолжение:"
    )
    return chat_generate_text(
        llm,
        [{"role": "system", "content": system_prompt}, {"role": "user", "content": user}],
        max_new_tokens=chunk_max_tokens,
        temperature=temperature,
        top_p=top_p,
        repetition_penalty=repetition_penalty,
    )


def generate_by_tz(
    llm: Llm,
    *,
    system_prompt: str,
    user_prompt: str,
    max_new_tokens: int,
    temperature: float,
    top_p: float,
    repetition_penalty: float,
) -> str:
    user = (
        "По ТЗ ниже напиши полноценную сказку.\n\n"
        "Разрешён только развёрнутый повествовательный текст: ## Название, ### Пролог, ### Глава 1 … с абзацами и диалогами. "
        "Запрещено: оглавление, списки, тезисы, советы, рецензия. В конце — только финал.\n\n"
        "ТЗ:\n"
        f"{user_prompt}"
    )
    raw = chat_generate_text(
        llm,
        [{"role": "system", "content": system_prompt}, {"role": "user", "content": user}],
        max_new_tokens=max_new_tokens,
        temperature=temperature,
        top_p=top_p,
        repetition_penalty=repetition_penalty,
    )
    return strip_meta_tail(raw)


def generate_by_tz_incremental(
    llm: Llm,
    *,
    system_prompt: str,
    user_prompt: str,
    min_words: int,
    chunk_max_tokens: int,
    temperature: float,
    top_p: float,
    repetition_penalty: float,
    on_chunk=None,
) -> str:
    first_user = (
        "По ТЗ ниже напиши начало сказки: название, пролог и первую главу. "
        "Развёрнутый текст, не тезисы. Один фрагмент. Запрещено: советы и рецензия в конце.\n\n"
        "ТЗ:\n"
        f"{user_prompt}"
    )
    story = chat_generate_text(
        llm,
        [{"role": "system", "content": system_prompt}, {"role": "user", "content": first_user}],
        max_new_tokens=chunk_max_tokens,
        temperature=temperature,
        top_p=top_p,
        repetition_penalty=repetition_penalty,
    )
    story = strip_meta_tail(story)
    if on_chunk:
        on_chunk(1, story, word_count(story), story)
    chunk_num = 2
    while word_count(story) < min_words and chunk_num <= MAX_CHUNKS:
        continuation = _generate_continuation(
            llm,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            current_story=story,
            chunk_max_tokens=chunk_max_tokens,
            temperature=temperature,
            top_p=top_p,
            repetition_penalty=repetition_penalty,
        )
        if not continuation.strip():
            break
        story = (story.rstrip() + "\n\n" + continuation.strip()).strip()
        if on_chunk:
            on_chunk(chunk_num, continuation, word_count(story), story)
        chunk_num += 1
    return strip_meta_tail(story)


def _generate_revision_continuation(
    llm: Llm,
    *,
    system_prompt: str,
    user_prompt: str,
    feedback: str,
    current_story: str,
    chunk_max_tokens: int,
    temperature: float,
    top_p: float,
    repetition_penalty: float,
) -> str:
    words = current_story.split()
    tail = " ".join(words[-CONTINUE_CONTEXT_WORDS:]) if len(words) > CONTINUE_CONTEXT_WORDS else current_story
    user = (
        "Продолжи исправленную сказку по замечаниям редактора. Запрещено повторять написанное. Выведи только продолжение.\n\n"
        "Замечания редактора:\n"
        f"{feedback}\n\n"
        "ТЗ (напоминание):\n"
        f"{user_prompt}\n\n"
        "Конец текущего текста (продолжи после него):\n"
        f"{tail}\n\n"
        "Продолжение:"
    )
    return chat_generate_text(
        llm,
        [{"role": "system", "content": system_prompt}, {"role": "user", "content": user}],
        max_new_tokens=chunk_max_tokens,
        temperature=temperature,
        top_p=top_p,
        repetition_penalty=repetition_penalty,
    )


def revise_draft_by_feedback_incremental(
    llm: Llm,
    *,
    system_prompt: str,
    user_prompt: str,
    previous_story: str,
    feedback: str,
    min_words: int,
    chunk_max_tokens: int,
    temperature: float,
    top_p: float,
    repetition_penalty: float,
    on_chunk=None,
    revise_max_chars: Optional[int] = None,
    revise_head_chars: Optional[int] = None,
    revise_tail_chars: Optional[int] = None,
) -> str:
    story_for_prompt = _truncate_for_revise(
        previous_story,
        max_chars=revise_max_chars,
        head_chars=revise_head_chars,
        tail_chars=revise_tail_chars,
    )
    first_user = (
        "Перепиши сказку по ТЗ, учтя замечания редактора. Результат — только развёрнутый текст (пролог и главы, абзацы и диалоги). "
        "Запрещено: оглавление, тезисы, советы, рецензия. Выведи только начало (название, пролог, первая глава). Один фрагмент.\n\n"
        "ТЗ:\n"
        f"{user_prompt}\n\n"
        "Замечания редактора:\n"
        f"{feedback}\n\n"
        "Текущая версия (фрагмент):\n"
        f"{story_for_prompt}\n"
    )
    story = chat_generate_text(
        llm,
        [{"role": "system", "content": system_prompt}, {"role": "user", "content": first_user}],
        max_new_tokens=chunk_max_tokens,
        temperature=temperature,
        top_p=top_p,
        repetition_penalty=repetition_penalty,
    )
    story = strip_meta_tail(story)
    if on_chunk:
        on_chunk(1, story, word_count(story), story)
    chunk_num = 2
    while word_count(story) < min_words and chunk_num <= MAX_CHUNKS:
        continuation = _generate_revision_continuation(
            llm,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            feedback=feedback,
            current_story=story,
            chunk_max_tokens=chunk_max_tokens,
            temperature=temperature,
            top_p=top_p,
            repetition_penalty=repetition_penalty,
        )
        if not continuation.strip():
            break
        story = (story.rstrip() + "\n\n" + continuation.strip()).strip()
        if on_chunk:
            on_chunk(chunk_num, continuation, word_count(story), story)
        chunk_num += 1
    return strip_meta_tail(story)


def revise_draft_by_feedback(
    llm: Llm,
    *,
    system_prompt: str,
    user_prompt: str,
    previous_story: str,
    feedback: str,
    max_new_tokens: int,
    temperature: float,
    top_p: float,
    repetition_penalty: float,
    revise_max_chars: Optional[int] = None,
    revise_head_chars: Optional[int] = None,
    revise_tail_chars: Optional[int] = None,
) -> str:
    story_for_prompt = _truncate_for_revise(
        previous_story,
        max_chars=revise_max_chars,
        head_chars=revise_head_chars,
        tail_chars=revise_tail_chars,
    )
    revision_user = (
        "Перепиши сказку по ТЗ, учтя замечания редактора. Результат — только развёрнутый текст (пролог и главы, абзацы и диалоги). "
        "Запрещено: оглавление, тезисы, советы, рецензия.\n\n"
        "ТЗ:\n"
        f"{user_prompt}\n\n"
        "Замечания редактора:\n"
        f"{feedback}\n\n"
        "Текущая версия (фрагмент):\n"
        f"{story_for_prompt}\n"
    )
    raw = chat_generate_text(
        llm,
        [{"role": "system", "content": system_prompt}, {"role": "user", "content": revision_user}],
        max_new_tokens=max_new_tokens,
        temperature=temperature,
        top_p=top_p,
        repetition_penalty=repetition_penalty,
    )
    return strip_meta_tail(raw)


def generate_script_by_tz(
    llm: Llm | OpenAILlm | GeminiLlm | GroqLlm,
    *,
    system_prompt: str,
    user_prompt: str,
    max_new_tokens: int,
    temperature: float,
    top_p: float,
    repetition_penalty: float,
) -> str:
    user = (
        "По ТЗ ниже напиши сценарий сказки. Структура и разбивка — под эту историю: можно разное число глав/сцен, части вместо глав, разный ритм. "
        "Сценарий должен быть уникальным под ТЗ; запрещено подстраивать все сказки под одну схему. "
        "В сценах: место/ситуация, реплики (например «— Текст.») или действия — как подходит по тону ТЗ. "
        "Запрещено: длинные описания, оглавление, списки. Выведи только текст сценария.\n\n"
        "ТЗ:\n"
        f"{user_prompt}"
    )
    raw = chat_generate_text(
        llm,
        [{"role": "system", "content": system_prompt}, {"role": "user", "content": user}],
        max_new_tokens=max_new_tokens,
        temperature=temperature,
        top_p=top_p,
        repetition_penalty=repetition_penalty,
    )
    return strip_meta_tail(raw)


def _generate_script_continuation(
    llm: Llm | OpenAILlm | GeminiLlm | GroqLlm,
    *,
    system_prompt: str,
    user_prompt: str,
    current_script: str,
    chunk_max_tokens: int,
    temperature: float,
    top_p: float,
    repetition_penalty: float,
) -> str:
    words = current_script.split()
    tail = " ".join(words[-SCRIPT_CONTINUE_CONTEXT_WORDS:]) if len(words) > SCRIPT_CONTINUE_CONTEXT_WORDS else current_script
    user = (
        "Продолжи сценарий в том же стиле и структуре. Запрещено повторять написанное. Выведи только продолжение (следующие сцены/главы).\n\n"
        "ТЗ:\n"
        f"{user_prompt}\n\n"
        "Конец текущего сценария (продолжи после него):\n"
        f"{tail}\n\n"
        "Продолжение:"
    )
    return chat_generate_text(
        llm,
        [{"role": "system", "content": system_prompt}, {"role": "user", "content": user}],
        max_new_tokens=chunk_max_tokens,
        temperature=temperature,
        top_p=top_p,
        repetition_penalty=repetition_penalty,
    )


def generate_script_by_tz_incremental(
    llm: Llm | OpenAILlm | GeminiLlm | GroqLlm,
    *,
    system_prompt: str,
    user_prompt: str,
    min_words: int,
    chunk_max_tokens: int,
    temperature: float,
    top_p: float,
    repetition_penalty: float,
    on_chunk=None,
) -> str:
    first_user = (
        "По ТЗ ниже напиши начало сценария: структура и тон — под эту историю (уникально под ТЗ, не шаблон). "
        "Реплики или действия — как уместно. Один фрагмент. Запрещено: длинные описания.\n\n"
        "ТЗ:\n"
        f"{user_prompt}"
    )
    script = chat_generate_text(
        llm,
        [{"role": "system", "content": system_prompt}, {"role": "user", "content": first_user}],
        max_new_tokens=chunk_max_tokens,
        temperature=temperature,
        top_p=top_p,
        repetition_penalty=repetition_penalty,
    )
    script = strip_meta_tail(script)
    if on_chunk:
        on_chunk(1, script, word_count(script), script)
    chunk_num = 2
    while word_count(script) < min_words and chunk_num <= MAX_SCRIPT_CHUNKS:
        continuation = _generate_script_continuation(
            llm,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            current_script=script,
            chunk_max_tokens=chunk_max_tokens,
            temperature=temperature,
            top_p=top_p,
            repetition_penalty=repetition_penalty,
        )
        if not continuation.strip():
            break
        script = (script.rstrip() + "\n\n" + continuation.strip()).strip()
        if on_chunk:
            on_chunk(chunk_num, continuation, word_count(script), script)
        chunk_num += 1
    return strip_meta_tail(script)


def revise_script_by_feedback(
    llm: Llm | OpenAILlm | GeminiLlm | GroqLlm,
    *,
    system_prompt: str,
    user_prompt: str,
    previous_script: str,
    feedback: str,
    max_new_tokens: int,
    temperature: float,
    top_p: float,
    repetition_penalty: float,
    revise_max_chars: Optional[int] = None,
    revise_head_chars: Optional[int] = None,
    revise_tail_chars: Optional[int] = None,
) -> str:
    script_for_prompt = _truncate_for_revise(
        previous_script,
        max_chars=revise_max_chars,
        head_chars=revise_head_chars,
        tail_chars=revise_tail_chars,
    )
    user = (
        "Перепиши сценарий по ТЗ с учётом замечаний. Сохрани уникальность структуры и тона под это ТЗ. "
        "Запрещено: оглавление, списки. Выведи только текст сценария.\n\n"
        "ТЗ:\n"
        f"{user_prompt}\n\n"
        "Замечания:\n"
        f"{feedback}\n\n"
        "Текущий сценарий (фрагмент):\n"
        f"{script_for_prompt}\n"
    )
    raw = chat_generate_text(
        llm,
        [{"role": "system", "content": system_prompt}, {"role": "user", "content": user}],
        max_new_tokens=max_new_tokens,
        temperature=temperature,
        top_p=top_p,
        repetition_penalty=repetition_penalty,
    )
    return strip_meta_tail(raw)


def _generate_story_from_script_continuation(
    llm: Llm | OpenAILlm | GeminiLlm | GroqLlm,
    *,
    system_prompt: str,
    script: str,
    tz_prompt: str,
    current_story: str,
    chunk_max_tokens: int,
    temperature: float,
    top_p: float,
    repetition_penalty: float,
    script_tail_words: Optional[int] = None,
    story_tail_words: Optional[int] = None,
) -> str:
    stw = script_tail_words if script_tail_words is not None else SCRIPT_TAIL_FOR_STORY_WORDS
    ctw = story_tail_words if story_tail_words is not None else STORY_FROM_SCRIPT_CONTINUE_CONTEXT_WORDS
    script_words = script.split()
    script_tail = " ".join(script_words[-stw:]) if len(script_words) > stw else script
    story_words = current_story.split()
    story_tail = " ".join(story_words[-ctw:]) if len(story_words) > ctw else current_story
    user = (
        "Продолжи сказку по сценарию. Запрещено повторять написанное. Выведи только продолжение текста.\n\n"
        "ТЗ (напоминание):\n"
        f"{tz_prompt}\n\n"
        "Сценарий (конец):\n"
        f"{script_tail}\n\n"
        "Конец текущего текста сказки (продолжи после него):\n"
        f"{story_tail}\n\n"
        "Продолжение:"
    )
    return chat_generate_text(
        llm,
        [{"role": "system", "content": system_prompt}, {"role": "user", "content": user}],
        max_new_tokens=chunk_max_tokens,
        temperature=temperature,
        top_p=top_p,
        repetition_penalty=repetition_penalty,
    )


def generate_story_from_script_incremental(
    llm: Llm | OpenAILlm | GeminiLlm | GroqLlm,
    *,
    script: str,
    tz_prompt: str,
    system_prompt: str,
    min_words: int,
    chunk_max_tokens: int,
    temperature: float = 0.8,
    top_p: float = 0.9,
    repetition_penalty: float = 1.05,
    on_chunk=None,
    script_tail_words: Optional[int] = None,
    story_tail_words: Optional[int] = None,
    script_max_words_first: Optional[int] = None,
) -> str:
    smf = script_max_words_first if script_max_words_first is not None else SCRIPT_MAX_WORDS_FOR_FIRST_STORY
    script_words = script.split()
    script_for_first = " ".join(script_words[:smf]) if len(script_words) > smf else script
    first_user = (
        "По сценарию и ТЗ напиши начало сказки: название, пролог и первую главу. "
        "Развёрнутый текст, не тезисы. Один фрагмент. Запрещено: советы и рецензия в конце.\n\n"
        "ТЗ (напоминание):\n"
        f"{tz_prompt}\n\n"
        "Сценарий:\n"
        f"{script_for_first}\n"
    )
    story = chat_generate_text(
        llm,
        [{"role": "system", "content": system_prompt}, {"role": "user", "content": first_user}],
        max_new_tokens=chunk_max_tokens,
        temperature=temperature,
        top_p=top_p,
        repetition_penalty=repetition_penalty,
    )
    story = strip_meta_tail(story)
    if on_chunk:
        on_chunk(1, story, word_count(story), story)
    chunk_num = 2
    while word_count(story) < min_words and chunk_num <= MAX_CHUNKS:
        continuation = _generate_story_from_script_continuation(
            llm,
            system_prompt=system_prompt,
            script=script,
            tz_prompt=tz_prompt,
            current_story=story,
            chunk_max_tokens=chunk_max_tokens,
            temperature=temperature,
            top_p=top_p,
            repetition_penalty=repetition_penalty,
            script_tail_words=script_tail_words,
            story_tail_words=story_tail_words,
        )
        continuation = strip_meta_tail(continuation)
        if not continuation.strip():
            break
        story = (story.rstrip() + "\n\n" + continuation.strip()).strip()
        if on_chunk:
            on_chunk(chunk_num, continuation, word_count(story), story)
        chunk_num += 1
    return strip_meta_tail(story)


def generate_story_from_script(
    llm: Llm | OpenAILlm | GeminiLlm | GroqLlm,
    *,
    script: str,
    tz_prompt: str,
    system_prompt: str,
    max_new_tokens: int,
    min_words_hint: int = 0,
    temperature: float = 0.8,
    top_p: float = 0.9,
    repetition_penalty: float = 1.05,
) -> str:
    hint = f" Целевой объём текста сказки: примерно {min_words_hint} слов." if min_words_hint > 0 else ""
    user = (
        "По сценарию ниже преврати его в сказку для чтения: сохрани структуру и диалоги, добавь описания и атмосферу. "
        "Сплошной повествовательный текст. Запрещено: советы и рецензия в конце. "
        f"{hint}\n\n"
        "ТЗ (напоминание):\n"
        f"{tz_prompt}\n\n"
        "Сценарий:\n"
        f"{script}\n"
    )
    raw = chat_generate_text(
        llm,
        [{"role": "system", "content": system_prompt}, {"role": "user", "content": user}],
        max_new_tokens=max_new_tokens,
        temperature=temperature,
        top_p=top_p,
        repetition_penalty=repetition_penalty,
    )
    return strip_meta_tail(raw)
