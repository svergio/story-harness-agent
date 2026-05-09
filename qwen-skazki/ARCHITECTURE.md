# Архитектура qwen-skazki (DDD)

## 1. Обзор и единый язык

Система по запросу пользователя формулирует ТЗ сказки; при включённом этапе сценария генерирует сценарий и проверяет его первым ревьювером, затем по сценарию — полноценную сказку и проверяет вторым ревьювером. При двух провалах подряд на этапе сценария — перегенерация ТЗ; при двух провалах подряд на этапе сказки — перегенерация сценария. Режим `--skip-script` даёт прежний поток: ТЗ → черновик сказки → один ревьювер. Модель можно дообучать на сказках из корня родительского каталога (train data).

**Единый язык (Ubiquitous Language):**

| Термин | Значение |
|--------|----------|
| Запрос | Идея пользователя на естественном языке (тема, герои, тон, объём). |
| ТЗ (Промпт) | Формализованное техническое задание на сказку: сюжет, структура, тон, объём. |
| Сценарий | Структурированный план сказки: название, пролог, главы с подзаголовками и репликами в формате «— Реплика.»; без длинных описаний. |
| Черновик сказки | Сгенерированный текст сказки до принятия ревью. |
| Ревью (черновика/сценария) | Оценка текста: соответствие ТЗ, структура, метрики; вердикт (принять/отклонить) и фидбек. |
| Фидбек | Конкретные замечания для перегенерации или ревизии. |
| Валидация объёма | Подсчёт слов и времени чтения (доменная проверка, не доверяется LLM). |

## 2. Bounded Contexts

```mermaid
flowchart LR
  subgraph app [Application]
    Generate[Generate Application Service]
  end
  subgraph ctx_prompt [Контекст: Формулирование ТЗ]
    NL2Prompt[Формулирование ТЗ из запроса]
    BuildPrompt[Сборка ТЗ по теме]
  end
  subgraph ctx_gen [Контекст: Генерация]
    ScriptByTz[Генерация сценария по ТЗ]
    StoryByScript[Генерация сказки по сценарию]
    StoryByTz[Генерация сказки по ТЗ]
    ReviseScript[Ревизия сценария по фидбеку]
    ReviseDraft[Ревизия черновика по фидбеку]
  end
  subgraph ctx_review [Контекст: Ревью и валидация]
    ReviewScript[Ревью сценария]
    ReviewDraft[Ревью черновика сказки]
    ReadingMetrics[Метрики чтения]
  end
  Generate --> NL2Prompt
  Generate --> BuildPrompt
  Generate --> ScriptByTz
  Generate --> StoryByScript
  Generate --> StoryByTz
  Generate --> ReviseScript
  Generate --> ReviseDraft
  Generate --> ReviewScript
  Generate --> ReviewDraft
  ReviewScript --> ReadingMetrics
  ReviewDraft --> ReadingMetrics
```

- **Формулирование ТЗ (Prompting):** из Запроса получаем ТЗ (value object: system_prompt + user_prompt); опционально — сборка ТЗ по теме без LLM.
- **Генерация (Generation):** по ТЗ — сценарий; по сценарию — сказка; по ТЗ без сценария — сказка (режим `--skip-script`). Ревизия сценария и черновика по фидбеку.
- **Ревью и валидация (Review):** ревьювер сценария (структура, диалоги, минимум слов) и ревьювер черновика (соответствие ТЗ, объём, время чтения); оба возвращают ReviewResult (score, pass_ok, feedback, reasons, word_count, reading_time_minutes). Метрики чтения считаются доменным сервисом, не LLM.

## 3. Агрегаты и value objects

- **ТЗ (PromptSpec):** value object; system_prompt и user_prompt (тон и объём в формулировках).
- **Сценарий:** текст (string); результат доменного сервиса «Генерация сценария по ТЗ».
- **Черновик сказки:** текст (string); результат доменного сервиса «Генерация сказки по сценарию» или «Генерация сказки по ТЗ».
- **Ревью (ReviewResult):** общий тип для ревью сценария и ревью черновика — score, pass_ok, feedback, reasons, word_count, reading_time_minutes.
- **Метрики чтения (ReadingMetrics / ReadingValidationResult):** value objects в контексте «Ревью»; считаются доменным сервисом «Метрики чтения».

## 4. Domain Services

| Контекст | Domain Service | Вход | Выход | Реализация |
|----------|----------------|------|-------|------------|
| Формулирование ТЗ | Формулирование ТЗ из запроса (NL2Prompt) | Запрос, возраст | ТЗ (PromptSpec) | [formulate_tz_service.py](src/qwen_skazki/prompting/formulate_tz_service.py) |
| Формулирование ТЗ | Сборка ТЗ по теме (без LLM) | Тема, возраст | ТЗ (PromptSpec) | [build_prompt_service.py](src/qwen_skazki/prompting/build_prompt_service.py) |
| Генерация | Генерация сценария по ТЗ | ТЗ (system/user prompt) | Сценарий (текст) | [generate_by_tz_service.py](src/qwen_skazki/generation/generate_by_tz_service.py) |
| Генерация | Ревизия сценария по фидбеку | ТЗ, предыдущий сценарий, фидбек | Новый сценарий | [generate_by_tz_service.py](src/qwen_skazki/generation/generate_by_tz_service.py) |
| Генерация | Генерация сказки по сценарию | Сценарий, ТЗ, system_prompt | Черновик сказки | [generate_by_tz_service.py](src/qwen_skazki/generation/generate_by_tz_service.py) |
| Генерация | Генерация сказки по ТЗ | ТЗ | Черновик сказки | [generate_by_tz_service.py](src/qwen_skazki/generation/generate_by_tz_service.py) |
| Генерация | Ревизия черновика по фидбеку | ТЗ, черновик, фидбек | Новый черновик | [generate_by_tz_service.py](src/qwen_skazki/generation/generate_by_tz_service.py) |
| Ревью | Метрики чтения | Текст, возраст, ограничения | ReadingValidationResult | [reading_metrics_service.py](src/qwen_skazki/review/reading_metrics_service.py) |
| Ревью | Ревью сценария | Сценарий, ТЗ (user_prompt), возраст, min_score, min_words_script | ReviewResult | [review_script_service.py](src/qwen_skazki/review/review_script_service.py) |
| Ревью | Ревью черновика сказки | Черновик, ТЗ, возраст, пороги | ReviewResult | [review_draft_service.py](src/qwen_skazki/review/review_draft_service.py) |

Ревью сценария: эвристики проверяют минимальную связность и объём (наличие структуры — пролог/глава/часть/сцена, диалоги или реплики, минимум слов, локализация), а не фиксированный набор заголовков; плюс LLM-оценка по ТЗ. Ревью черновика: объём, минимальная структура (пролог/глава/часть/сцена/эпилог или явное завершение), локализация, LLM-оценка по ТЗ, валидация времени чтения через «Метрики чтения». Результаты генерации (сценарий, черновик) перед сохранением и передачей в ревью проходят через очистку артефактов: удаляются блоки `<think>...</think>` и мета-хвосты; содержимое think-блоков логируется в консоль для отладки.

## 5. Application Service и поток

**Application Service:** [generate.py](generate.py) — оркестрация без доменной логики.

**Вход:** human prompt (`--request` / `--request-file`) или готовая ТЗ (`--tz-file`). ТЗ при необходимости формируется через NL2Prompt.

**Режим с этапом сценария (по умолчанию, без `--skip-script`):**

1. ТЗ один раз из запроса (или из `--tz-file`).
2. **Этап сценария** (до лимита перегенераций ТЗ `--max-tz-regen`):
   - Попытка 1: генерация сценария по ТЗ → ревью сценария. Pass → этап сказки.
   - Попытка 2: ревизия сценария по фидбеку → ревью сценария. Pass → этап сказки.
   - Два провала подряд → перегенерация ТЗ, повтор этапа сценария.
3. **Этап сказки** (до лимита перегенераций сценария `--max-script-regen`):
   - Попытка 1: генерация сказки по сценарию → ревью черновика. Pass → сохранение.
   - Попытка 2: ревизия черновика по фидбеку → ревью черновика. Pass → сохранение.
   - Два провала подряд → перегенерация сценария по текущему ТЗ, повтор этапа сказки.
4. Сохранение: сказка в `out_path`, meta с `review` и при наличии этапа сценария — `script_review`.

**Режим без сценария (`--skip-script`):** ТЗ → цикл генерация/ревизия черновика + ревью черновика (как раньше), до max_attempts.

Решение о перегенерации ТЗ/сценария и лимиты попыток — в Application Service; домен возвращает только вердикт и фидбек.

**Формальная проверка пайплайна (нумерация шагов):** 0 (human prompt) → 1.1 (ТЗ) → [1.1 ревью ТЗ — в плане, пока не реализовано] → 2.1.1 (скрипт 1) → 2.1.2 (ревью скрипта) → при fail: 2.2.1 (скрипт 2) → 2.2.2 (ревью) → при fail: перегенерация ТЗ → 3.1.1 (сказка v1) → 3.1.2 (ревью сказки) → при fail: 3.2.1 (ревизия сказки) → 3.2.2 (ревью) → при fail: перегенерация сценария (2.1.1). Подробная таблица и mermaid-диаграмма — в [.cursor/plans/pipeline_tz_script_story_7944d38a.plan.md](../.cursor/plans/pipeline_tz_script_story_7944d38a.plan.md).

## 6. Цикл генерации (диаграмма потока)

```mermaid
flowchart TB
  A[Human prompt / TZ file]
  C[TZ from NL2Prompt or file]
  D[generate_script_by_tz]
  E[review_script]
  F{pass?}
  RevS[revise_script_by_feedback]
  G[generate_story_from_script]
  H[review_draft]
  I{pass?}
  J[story + meta]
  RevT[revise_draft_by_feedback]
  R1[regenerate TZ]
  R2[regenerate script]
  A --> C
  C --> D
  D --> E
  E --> F
  F -->|yes| G
  F -->|no 1st| RevS
  RevS --> E
  F -->|no 2nd| R1
  R1 --> C
  G --> H
  H --> I
  I -->|yes| J
  I -->|no 1st| RevT
  RevT --> H
  I -->|no 2nd| R2
  R2 --> D
```

При `--skip-script` поток: C → генерация сказки по ТЗ (generate_by_tz / incremental) → H → I; при I=no — ревизия черновика → H.

## 7. Train data и финтюнинг

**Источник:** корень каталога «сказаки» (родитель к `qwen-skazki/`).

**Формат пар:** сказка — `*.md`; ТЗ — `Промт сказки — <название>.md` или `Промт <название>.md`. Пара (ТЗ, сказка) = один пример для обучения «по ТЗ → текст». Датасет собирается и используется отдельным пайплайном финтюнинга (вне Application Service).

После финтюнинга та же доменная схема: те же Domain Services, подставляется дообученная модель (например, через `--model`).

## 8. Маппинг: контексты и код

| Контекст / артефакт | Модуль / файл |
|---------------------|----------------|
| Application Service | [generate.py](generate.py) (корень проекта) |
| Запись промежуточных результатов (ревью, чекпоинты, OOM state) | [src/qwen_skazki/application/persistence.py](src/qwen_skazki/application/persistence.py) |
| **Формулирование ТЗ** | |
| Value: PromptSpec | [src/qwen_skazki/prompting/value_objects.py](src/qwen_skazki/prompting/value_objects.py) |
| Domain Service: формулирование ТЗ из запроса (NL2Prompt) | [src/qwen_skazki/prompting/formulate_tz_service.py](src/qwen_skazki/prompting/formulate_tz_service.py) |
| Domain Service: сборка ТЗ по теме (без LLM) | [src/qwen_skazki/prompting/build_prompt_service.py](src/qwen_skazki/prompting/build_prompt_service.py) |
| **Генерация** | |
| Domain Service: генерация по ТЗ, по сценарию, ревизия черновика и сценария | [src/qwen_skazki/generation/generate_by_tz_service.py](src/qwen_skazki/generation/generate_by_tz_service.py) |
| **Ревью и валидация** | |
| Value: ReviewResult, ReadingMetrics, ReadingValidationResult | [src/qwen_skazki/review/value_objects.py](src/qwen_skazki/review/value_objects.py) |
| Domain Service: метрики чтения | [src/qwen_skazki/review/reading_metrics_service.py](src/qwen_skazki/review/reading_metrics_service.py) |
| Domain Service: ревью сценария | [src/qwen_skazki/review/review_script_service.py](src/qwen_skazki/review/review_script_service.py) |
| Domain Service: ревью черновика сказки | [src/qwen_skazki/review/review_draft_service.py](src/qwen_skazki/review/review_draft_service.py) |
| **Инфраструктура** | |
| LLM: загрузка и генерация | [src/qwen_skazki/infrastructure/llm.py](src/qwen_skazki/infrastructure/llm.py) |
| Лимиты моделей (контекстное окно, макс. выход) | [src/qwen_skazki/infrastructure/model_limits.py](src/qwen_skazki/infrastructure/model_limits.py) |

### Лимиты моделей и контекстное окно

Регистр лимитов по модели ([model_limits.py](src/qwen_skazki/infrastructure/model_limits.py)) задаёт для каждого бэкенда или модели:
- **context_window_tokens** — макс. размер входа (контекста);
- **max_output_tokens** — макс. токенов ответа за один вызов.

По ним выводятся производные лимиты:
- **max_new_tokens** и **chunk_tokens** для генерации ограничиваются сверху значением `max_output_tokens` модели.
- Длина промпта для ревью сценария и ревью черновика (**review_max_chars**, **script_review_max_chars**) — как доля контекстного окна с резервом под ответ (по умолчанию до 12% контекста в символах, не более 8–12K символов).
- Ревизия (**revise_max_chars**) — та же логика, чтобы «предыдущий текст + ответ» укладывались в контекст.

Для неизвестной модели используется консервативный дефолт (8K контекст, 4K выход). Примеры: Groq (`groq:`) — 131K/65K; OpenAI API (`openai:`) — 128K/16K; Gemini (`gemini:`) — 128K/8K; локальные Qwen — дефолт.

**CLI (generate.py):** `--skip-script` (ТЗ → сразу сказка), `--max-tz-regen`, `--max-script-regen`, `--min-script-words`, `--chunk-tokens`, `--story-attempts`. Поддержка API backends: `openai:`, `gemini:`, `groq:` (см. README). Мета при сохранении: `review`, `script_review` (если был этап сценария).

Структура пакетов: `prompting/`, `generation/`, `review/`, `infrastructure/` — по одному bounded context на пакет.
