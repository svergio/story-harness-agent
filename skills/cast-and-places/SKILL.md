---
name: cast-and-places
description: Story bible card contract. Write character cards with Faker names, age and billing, place cards, and appearance tokens. Cast size comes from brief.md.
---

# Cast and places

The bible is the single source of truth. Cast size comes from `brief.md`: `cast_mains` and `cast_supporting`. A short tale with two characters still works. An ensemble of about 5 mains and about 30 secondaries must finish, not be refused.

## Ids

- Latin kebab-case, 1-64 chars. Transliterate Russian names: Алиса -> `alisa`.
- The file name is the id. Never rename an id after writing it.
- Unique `id` and unique `name` for the whole cast.

## Names

- Call `suggest_names(count, gender, adult=...)` and pick from its output. Page until the brief count is met.
- Do not invent default model names such as Elara, Lyra, Kael, Vance, Thorne, Blackwood, Sinclair. Heroes named in the brief stay.
- When the brief is adult (`age` over 12 or `rating` 16+ / 18+), use `suggest_names(adult=true)`.
- Animals and magic beings may keep a title instead of a person name when the genre is a fairy tale.
- Heroes from the brief can be agents, lovers, detectives, foxes or owls.

## How to write a large cast

Write mains first, then secondaries in batches of about 5-8 cards. Use `todo` and `plan_board`. Existing cards stay; add only missing characters.

## Character card: bible/characters/<id>.md

Main cards keep the full contract: `id`, `name`, `role`, `gender`, `age`, `billing: main`, appearance tokens, traits, goal, fear, voice.

```markdown
---
id: alisa
name: Алиса
role: hero
gender: female
age: 7
billing: main
appearance:
  - small red fox cub
  - green knitted scarf
  - white tip on the tail
traits:
  - любопытная
---

# Алиса

Хочет: вернуть звезду. Боится: темноты. Говорит быстро.
```

Supporting cards stay short: `id`, `name`, `role`, `gender`, `age`, `billing: supporting`, 3 appearance tokens, one-line function in the story.

- `gender`: `male`, `female` or `neuter`.
- `appearance`: short English visual noun phrases. Mains: 3-6. Supporting: 3.
- Erotica scenes need every participant `age` 18 or older on the card. Never sexualize a minor.
- Save each `id = name` pair with `memory` so later roles keep spelling.

## Place card: bible/places/<id>.md

See `location-design`. Contract: `id`, `name`, `mood`, `sensory` (exactly 3), `beats: []`.

## visual-lock.md

The harness builds it from the cards. Supporting cards still enter `visual-lock.md`. Style comes from `genre` and `setting`.
