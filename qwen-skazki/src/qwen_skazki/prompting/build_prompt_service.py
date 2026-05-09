from __future__ import annotations

from qwen_skazki.prompting.value_objects import PromptSpec


def build_system_prompt(age: int) -> str:
    if age >= 14:
        audience = "Аудитория: 14+ (молодёжь). Допустима романтика, без откровенного контента. "
    else:
        audience = f"Аудитория: ребёнок {age} лет. "
    return (
        "Ты — писатель-сказочник. По ТЗ пиши только развёрнутый текст сказки: пролог и главы. "
        "Запрещено: оглавление, перечень глав, тезисы, комментарии, советы, рецензия. Разрешён только сплошной повествовательный текст. "
        "Язык: русский. "
        f"{audience}"
        "Добрый тон, цельный сюжет. Запрещено упоминать ИИ и модели."
    )


def build_user_prompt(theme: str) -> str:
    theme = (theme or "").strip()
    if not theme:
        theme = "волшебная долина, река времени и три желания"
    return (
        "Придумай оригинальную сказку по параметрам ниже.\n\n"
        f"Тема/сеттинг: {theme}\n"
        "Главные герои: 2–3 персонажа с разными характерами\n"
        "Конфликт: мягкий, без мрака; опасность преодолима\n"
        "Финал: тёплый, с понятной моралью\n"
        "Объём: примерно 900–1600 слов\n\n"
        "Выведи: заголовок, короткий пролог (1 абзац), 3–5 глав с подзаголовками, эпилог (1 абзац). Только сплошной текст сказки."
    )


def build_prompt_spec_from_theme(theme: str, age: int) -> PromptSpec:
    return PromptSpec(
        system_prompt=build_system_prompt(age),
        user_prompt=build_user_prompt(theme),
    )
