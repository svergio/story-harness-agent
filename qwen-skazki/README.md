# Qwen: генератор сказок

Минимальный проект для генерации сказок с моделью Qwen через Hugging Face Transformers.

## Пайплайн

0. **Человеческий промпт** — идея в свободной форме (файл `--request-file` или `--request`).
1. **ТЗ** — генерируется из запроса (NL2Prompt); обязательны объём, идея, ориентир финала; остальная структура — на усмотрение модели (см. [ARCHITECTURE.md](ARCHITECTURE.md)). В промптах по умолчанию ориентир 25–30 минут чтения.
2. **Сценарий** — по ТЗ генерируется сценарий (название, пролог, главы с репликами «— Текст.»). Попытка 1 → ревью сценария; при не прохождении — попытка 2 (ревизия по фидбеку) → ревью. Два провала подряд → перегенерация ТЗ (лимит `--max-tz-regen`), затем снова этап сценария.
3. **Сказка** — по сценарию генерируется полноценный текст (пролог, главы с абзацами и диалогами). Попытка 1 → ревью сказки; при не прохождении — попытка 2 (ревизия черновика по фидбеку) → ревью. Два провала подряд → перегенерация сценария (лимит `--max-script-regen`), затем снова этап сказки.
4. **Финал** — принятая сказка в `stories/<timestamp>/story.md` и meta в `story.md.meta.json`.

Режим без сценария: `--skip-script` (ТЗ → сразу генерация сказки по ТЗ, один ревьювер). Подробнее: [ARCHITECTURE.md](ARCHITECTURE.md).

## MVP

Одна команда запускает полный цикл: Запрос → ТЗ → цикл (Генерация/Ревизия → Ревью) до принятия или лимита попыток. Результат: `stories/<timestamp>.md` и `*.meta.json`.

**Одна команда:**

```bash
python3 generate.py --request "идея сказки"
```

Для целевого времени чтения (например, 30–50 минут):

```bash
python3 generate.py --request "..." --reading-min-minutes 30 --reading-max-minutes 50
```

Запрос из файла (промт пользователя превращается в ТЗ; блок от «## Промт / ТЗ» до конца, обязательны объём, идея, ориентир финала; остальное — на усмотрение модели):

```bash
python3 generate.py --request-file "../человеческий прост Амулет живого леса.md"
```

Готовое ТЗ из test data (без вызова NL2Prompt; для длинной сказки задайте объём и лимит токенов):

```bash
python3 generate.py --tz-file "../Промт Амулет Живого Леса.md" \
  --reading-min-minutes 30 --reading-max-minutes 50 \
  --min-words 3600 --max-new-tokens 4096
```

Для сказок на 30–50 минут чтения нужны большие `--max-new-tokens` (например 4096 или 8192) и соответствующие `--min-words` (например 3600 при 120 wpm).

В MVP не входят: BERT для эмоционального тона частей текста; пайплайн финтюнинга. Train data в корне каталога «сказаки» (родитель к `qwen-skazki/`) предназначены для будущего финтюнинга.

## Быстрый старт

Для загрузки моделей с Hugging Face можно задать токен (read достаточно):

```bash
export HF_TOKEN=hf_...
```

Токен не должен попадать в репозиторий.

1) Создайте виртуальное окружение и установите зависимости:

```bash
cd "qwen-skazki"
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

2) Проверьте окружение и инициализацию (модули и устройство: MPS/CUDA/CPU):

```bash
python3 check_env.py
```

С загрузкой модели (перед первым полным запуском):

```bash
python3 check_env.py --load-model
```

Модели с GitHub (QwenLM), без Hugging Face:

```bash
python3 clone_from_github.py
```

Клонирует Qwen2.5 и Qwen3 в `models/`. Дальше: `--model models/Qwen2.5/...` (путь к папке с config.json и весами). При необходимости в клоне выполните `git lfs pull` для весов.

Либо скачать 0.5B и 1.5B с Hugging Face в кэш: `python3 download_models.py`. Тогда: `--model Qwen/Qwen2.5-0.5B-Instruct` или `Qwen/Qwen2.5-1.5B-Instruct`.

**API backends (без локальных моделей):**

Для использования API backends вместо локальных моделей:

```bash
export OPENAI_API_KEY=sk-...      # для OpenAI
export GEMINI_API_KEY=...         # для Gemini (или GOOGLE_API_KEY)
export GROQ_API_KEY=...           # для Groq (рекомендуется!)
```

Затем запустите с префиксом модели:

```bash
python3 generate.py --model "groq:qwen/qwen3-32b" --request "ваша идея"
python3 generate.py --model "openai:gpt-4o-mini" --request "ваша идея"
python3 generate.py --model "gemini:gemini-2.5-flash" --request "ваша идея"
```

**Рекомендация:** Groq API — быстрый и с хорошими лимитами. Рекомендуемая модель `qwen/qwen3-32b`:
- **60 запросов в минуту (RPM)** — достаточно для быстрой генерации
- **6K токенов в минуту (TPM)** — хватает для длинных текстов
- **1K запросов в день (RPD)** — достаточно для множества экспериментов
- Хорошее качество генерации на русском языке

**Важно:** На бесплатном тарифе Gemini API есть строгие лимиты:
- **5 запросов в минуту (RPM)** — между запросами автоматически добавляется задержка ~13 секунд
- **20 запросов в день (RPD)** — для полного пайплайна может не хватить

Для увеличения лимитов настройте billing в Google Cloud Console.

3) Сгенерируйте сказку:

```bash
python3 generate.py
```

Либо только проверка инициализации LLM без генерации: `python3 generate.py --check`.

Результат сохранится в `stories/`.

## Параметры

Пример (локальная модель):

```bash
python3 generate.py \
  --model "Qwen/Qwen2.5-3B-Instruct" \
  --age 9 \
  --request "долина, река времени и три желания" \
  --max-new-tokens 4000 \
  --temperature 0.8 \
  --top-p 0.9
```

С API (Groq, без локальной модели):

```bash
python3 generate.py --model "groq:qwen/qwen3-32b" --request-file "stories/.../генерация/request.txt"
```

Основные флаги:

- `--model`: идентификатор HF, путь к локальной папке, или API backend с префиксом:
  - `openai:gpt-4o-mini` / `openai:gpt-4o` (нужен `OPENAI_API_KEY`)
  - `gemini:gemini-2.5-flash` (нужен `GEMINI_API_KEY` или `GOOGLE_API_KEY`)
  - `groq:qwen/qwen3-32b` (рекомендуется; нужен `GROQ_API_KEY`)
  - По умолчанию: `Qwen/Qwen2.5-7B-Instruct` (локальная модель)
- `--request`: человеческий запрос (тема/сеттинг/герои/стиль) на русском
- `--request-file`: путь к файлу с текстом запроса (приоритет над `--request`)
- `--tz-file`: путь к файлу с готовым ТЗ; не вызывать NL2Prompt, использовать ТЗ из файла
- `--theme`: алиас для `--request` (для совместимости)
- `--age`: возраст читателя
- `--max-new-tokens`: макс. токенов за вызов (по умолчанию 4000; для длинных сказок 25–30 мин достаточно)
- `--chunk-tokens`: макс. токенов за один шаг при пошаговой генерации сказки (по умолчанию 2000)
- `--out`: путь файла вывода (если не задан, создаётся `stories/<timestamp>/story.md`)
- `--max-attempts`: лимит попыток при `--skip-script`
- `--max-tz-regen`: лимит перегенераций ТЗ при двух провалах сценария (по умолчанию 2)
- `--max-script-regen`: лимит перегенераций сценария при двух провалах сказки (по умолчанию 2)
- `--story-attempts`: макс. попыток сказки (генерация + ревизия); 0 = авто (2 при сценарии)
- `--min-score`: минимальная оценка ревьювера (0–10), чтобы принять текст
- `--min-words`: минимум слов для валидации (подсчёт в коде)
- `--reading-min-minutes` / `--reading-max-minutes`: целевой диапазон времени чтения (мин)
- `--no-nl2prompt`: не вызывать LLM для ТЗ; собрать ТЗ по `--theme` (простые шаблоны)
- `--trust-remote-code`: включайте только если понимаете риск

Лимиты генерации (`--max-new-tokens`, `--chunk-tokens`) и длина промптов для ревью/ревизии зависят от выбранной модели (контекстное окно и макс. выход заданы в регистре по бэкенду). CLI-значения ограничиваются сверху возможностями модели; при необходимости их можно уменьшить вручную.

## Утилиты

### Ревью готовой пары ТЗ + сказка

Скрипт `run_review.py` позволяет запустить ревьювер на готовой паре файлов (ТЗ и сказка) без генерации:

```bash
python3 run_review.py --tz "../Промт сказки — Третье чистое желание.md" --story "../Третье чистое желание.md"
```

Только метрики без LLM (быстро):

```bash
python3 run_review.py --tz "..." --story "..." --metrics-only
```

Параметры: `--model`, `--age`, `--min-score`, `--min-words`, `--reading-min-minutes`, `--reading-max-minutes`.

## Примечания

- На CPU большие модели будут работать медленно. Для ноутбука обычно комфортнее 1.5B–3B.
- На ARM (MacBook M3 Pro и др.) используется ускоритель PyTorch MPS (Metal); модель загружается и переносится на устройство через `.to("mps")`.
- Модели с гита: `python3 clone_from_github.py` (QwenLM), затем `--model models/Qwen2.5/...`. Лёгкие с HF: `Qwen/Qwen2.5-0.5B-Instruct`, `Qwen/Qwen2.5-1.5B-Instruct` (`download_models.py`).
- Стиль и промпты: контекст «Формулирование ТЗ» — `src/qwen_skazki/prompting/`; ревью — `src/qwen_skazki/review/`.
- Модели с reasoning (например Qwen3-32B) могут выводить блоки `<think>...</think>`; они автоматически удаляются из сохраняемых файлов и логируются в консоль (`[reasoning N]`). В консоль также пишутся префиксы `[prompt:system]`, `[prompt:user]`, `[prompt:params]` перед каждым вызовом LLM (для отладки).

## Архитектура (DDD)

Подробно: [ARCHITECTURE.md](ARCHITECTURE.md). Модули по bounded context:

| Контекст | Пакет / файлы |
|----------|----------------|
| Application Service | `generate.py` |
| Формулирование ТЗ | `src/qwen_skazki/prompting/` (value_objects, formulate_tz_service, build_prompt_service) |
| Генерация сказки | `src/qwen_skazki/generation/` (generate_by_tz_service) |
| Ревью и валидация | `src/qwen_skazki/review/` (value_objects, reading_metrics_service, review_script_service, review_draft_service) |
| Инфраструктура | `src/qwen_skazki/infrastructure/` (llm, model_limits) |
