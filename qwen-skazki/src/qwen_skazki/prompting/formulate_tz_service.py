from __future__ import annotations

from qwen_skazki.infrastructure.llm import Llm, chat_generate_text
from qwen_skazki.prompting.value_objects import PromptSpec


def formulate_tz_from_request(
    llm: Llm,
    *,
    request: str,
    age: int,
    max_new_tokens: int = 650,
    temperature: float = 0.4,
    top_p: float = 0.9,
    repetition_penalty: float = 1.05,
) -> PromptSpec:
    request = (request or "").strip()
    if not request:
        request = "волшебная долина, река времени и три желания"

    system = (
        "Ты — редактор. Превращаешь запрос читателя в ТЗ для сказки. "
        "Сохрани смысл запроса; добавь объём, жанр, структуру (начало/середина/конец). "
        "Язык: только русский. Запрещено упоминать ИИ и модели."
    )
    user = (
        "По запросу ниже составь ТЗ для писателя-сказочника.\n\n"
        "Обязательный минимум в ТЗ: объём (или длительность чтения), идея/смысл истории, ориентир финала. "
        "Структура ТЗ — на твоё усмотрение: можно добавить жанр, тон, героев, повороты сюжета, разбивку по-разному (не обязательно «Начало / Середина / Конец»). "
        "ТЗ должно быть уникальным под этот запрос; запрещено подставлять одну и ту же схему под любую идею.\n\n"
        "Выведи только готовый блок от «## Промт / ТЗ» до конца ТЗ. Запрещено: любой текст до или после этого блока.\n\n"
        "Если в запросе объём меньше 10 минут чтения — укажи «25–30 минут чтения».\n\n"
        f"Возраст: {age}\n\n"
        f"Запрос:\n{request}"
    )

    tz = chat_generate_text(
        llm,
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        max_new_tokens=max_new_tokens,
        temperature=temperature,
        top_p=top_p,
        repetition_penalty=repetition_penalty,
    )

    if age >= 14:
        audience = "Целевая аудитория: 14+ (молодёжь). Допустима романтика, без откровенного контента. "
    else:
        audience = f"Целевая аудитория: ребёнок {age} лет. "
    story_system = (
        "Ты — писатель-сказочник. Пишешь сказку по ТЗ: пролог и главы, сплошной текст с описаниями и диалогами. "
        f"{audience}"
        "Добрый тон. Запрещено: грубая жестокость, секс, токсичная лексика, политика. "
        "Язык: только русский. Запрещено упоминать ИИ, нейросети, модели. "
        "Запрещено: оглавление, списки глав, тезисы, советы по улучшению, рецензия. Разрешён только сплошной повествовательный текст."
    )

    return PromptSpec(system_prompt=story_system, user_prompt=tz.strip())
