---
name: cast-and-places
description: Story bible card contract. Write character cards (bible/characters/<id>.md) with Faker names and fixed appearance tokens, place cards (bible/places/<id>.md) and visual-lock.md.
---

# Cast and places

The bible is the single source of truth. Every later role copies names, ids and appearance from these files. Write it once, precisely.

## Ids

- Latin kebab-case, 1-64 chars: `alisa`, `old-owl`, `dark-forest`. Transliterate Russian names: Алиса -> `alisa`.
- The file name is the id: `bible/characters/alisa.md`. Never rename an id after writing it.

## Names

- Call `suggest_names(count, gender)` and pick from its output. Do not invent human names. It returns `name | gender | id | full name`.
- Animals and magic beings may keep a fairy-tale title instead of a person name: Лиса, Сова, Ветер. Add a Faker first name only if the brief asks for named animals.
- Adults may use the full name with patronymic from `suggest_names(adult=true)`.
- One name per character, one character per name. No two names that start with the same three letters.

## Cast size

From `brief.md`: heroes listed there, plus only what the plot needs. Age 3-6: 2-4 characters. Age 7-12: 3-6. Fairy-tale roles to pick from: `hero`, `helper`, `donor` (tests the hero, gives a gift), `villain` or `obstacle`, `dispatcher` (sends the hero out), `family`, `false-hero`.

## Character card: bible/characters/<id>.md

```markdown
---
id: alisa
name: Алиса
role: hero
gender: female
appearance:
  - small red fox cub
  - green knitted scarf
  - white tip on the tail
traits:
  - любопытная
  - торопливая
---

# Алиса

Хочет: вернуть звезду над норой. Боится: темноты.
Говорит быстро, задаёт много вопросов.
```

- `gender`: `male`, `female` or `neuter` (for things like Солнце, Облако). Prose grammar follows it.
- `appearance`: 3-6 short English visual noun phrases (image models read English best). Species or body, one signature garment or object, one colour mark. Only what a painter can draw. No mood, no actions.
- `traits`: 2-4 words in the story language.
- Body: goal, fear, voice in 2-4 lines. No plot events.

## Place card: bible/places/<id>.md

See `location-design` for what makes a good place. Contract:

```markdown
---
id: dark-forest
name: Дремучий лес
mood: тревожное
sensory:
  - пахнет мокрым мхом
  - ели скрипят без ветра
  - под лапами хрустят шишки
beats: []
---

# Дремучий лес

Две-три строки: как выглядит, что здесь может случиться.
```

`beats` stays `[]` until the plot is locked; the planner's `plot.md` decides which beats happen here.

## visual-lock.md

Built from the cards. An optional `style` block, then one block per character, tokens joined with `, ` in card order, copied byte for byte:

```markdown
# Visual lock

Copy these lines verbatim into every image prompt. Never paraphrase, translate or reorder them.

## style

- tokens: children's book illustration, soft watercolor, warm light

## alisa

- name: Алиса
- tokens: small red fox cub, green knitted scarf, white tip on the tail
```

If `visual-lock.md` is in your write scope, write it in this exact format after all cards. Save each `id = name` pair with `memory` so later roles keep spelling.
