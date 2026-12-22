---
name: plot-plan
description: Plan the tale as chapters of beats tied to place ids, written to plot.md (and locations.md). No prose. Use after the bible exists and before any writing.
---

# Plot plan

Input: `brief.md`, `bible/characters/*.md`, `bible/places/*.md`. Output: `plot.md`, then `locations.md` if it is in your write scope. You plan; you do not write prose.

## Shape of a fairy tale

Use the classic chain, compressed to fit the length. For the full list of 31 functions call `load_skill("plot-plan", ref="propp")`.

1. Home and lack: something is missing or forbidden.
2. Departure: the hero leaves with a purpose.
3. Test by a donor or helper; the hero earns a gift by kindness or wit.
4. The other world: the main trial, using the gift.
5. Victory or solution: the lack is repaired.
6. Return: home changed; reward or lesson, matching `ending` in the brief.

Rule of three: repeat a trial or encounter three times with rising stakes when length allows. For ages 3-6 use one clear problem, no subplots.

## Size

| reading_minutes | chapters | beats total |
|---|---|---|
| 2-5 | 1-3 | 4-7 |
| 6-12 | 3-5 | 7-12 |
| 13-30 | 5-8 | 12-20 |

## Beat rules

- Each beat: who does what, where, and what changes. One sentence, story language.
- Every beat has a place id that exists in `bible/places/`. Every place card is used by at least one beat.
- Use only character names from `bible/characters/`. New characters are not allowed; ask for a cast change in your final answer instead.
- Every turn is earned: the hero solves the main problem by an action set up earlier (a gift, a kindness, a skill). No coincidence rescues.
- Plant before payoff: if beat b5 needs a key, an earlier beat shows the key.
- Call `sequentialthinking` before choosing the main trial and the ending.

## Output: plot.md

Exact format. Beat ids `b1`, `b2`, ... unique and in story order. Line = `- <beat id> | <place id> | <summary>`.

```markdown
# Лиса и пропавшая звезда

## Глава 1. Пропажа

- b1 | home-burrow | Алиса видит, что звезда над норой погасла, и мама не знает почему.
- b2 | dark-forest | Алиса уходит в лес искать звезду, хотя ей страшно.

## Глава 2. Сова

- b3 | dark-forest | Сова Марфа просит помочь распутать сеть; Алиса помогает и получает перо-фонарик.
- b4 | star-meadow | Перо светит, и Алиса находит звезду, застрявшую в паутине.

## Глава 3. Домой

- b5 | home-burrow | Звезда снова горит над норой; Алиса больше не боится темноты.
```

- Chapter headings: `## Глава N. Название` in Russian; for other languages use that language's word for chapter, same pattern.
- Nothing else inside chapters. An optional `## Заметки` section at the very end may list promises and payoffs in one line each.

## locations.md

Follow the format in `location-design`: route in beat order, one block per place with the beat ids from `plot.md`.

## Before finishing

Check: every place id exists; every card is used; every name is in the bible; chapter count matches the size table; the ending matches the brief. Fix the plan yourself before saving.
