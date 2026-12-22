---
name: plot-plan
description: Plan the story as chapters of beats tied to place ids, written to plot.md. Shape follows genre and setting from brief.md. No prose.
---

# Plot plan

Input: `brief.md`, `bible/characters/*.md`, `bible/places/*.md`. Output: `plot.md`. You plan; you do not write prose. The plot shape follows `genre` and `setting`. Scene turns and try-fail follow `story-craft`. Call `load_skill("story-craft", ref="scene")` before the main turn.

## Shape by genre

When `genre` is a fairy tale, use the classic chain. For the 31 functions call `load_skill("plot-plan", ref="propp")`.

1. Home and lack. 2. Departure. 3. Test and gift. 4. Main trial. 5. Lack repaired. 6. Ending from the brief.

A detective uses investigation beats: crime or puzzle, clues, false lead, reveal, ending from the brief.

Other genres follow their own beats. Setting details from `setting` must appear in places and beats.

Rule of three when length allows. For a young children's tale use one clear problem, no subplots.

## Size

Chapter and beat counts follow `reading_minutes` and cast size, not a 5-8 chapter ceiling. A long ensemble story may run many chapters. Short piece: few chapters. Keep every place card used.

## Beat rules

- Each beat: who wants what, what resists, where, and what changes. One sentence, story language. Prefer yes-but or no-and until the climax of that thread.
- After a costly beat, the next beat may be reaction and a new decision. Do not skip from disaster to the next attempt with no choice.
- Want and need: the visible want drives the beats; by the ending a costly choice shows what the hero needed.
- Every beat has a place id that exists in `bible/places/`. Every place card is used by at least one beat.
- Use only character names from `bible/characters/`. New characters are not allowed.
- Every turn is earned. Plant before payoff.
- Call `sequentialthinking` before choosing the main turn and the ending.
- Read mains in full. Use `story_rag` or `story_get` for a secondary when that name is needed.

## Output: plot.md

Exact format. Beat ids `b1`, `b2`, ... unique and in story order. Line = `- <beat id> | <place id> | <summary>`.

```markdown
# Лиса и пропавшая звезда

## Глава 1. Пропажа

- b1 | home-burrow | Алиса видит, что звезда над норой погасла, и мама не знает почему.
- b2 | dark-forest | Алиса уходит в лес искать звезду, хотя ей страшно.
```

- Chapter headings: `## Глава N. Название` in Russian; for other languages use that language's word for chapter.
- Nothing else inside chapters. An optional `## Заметки` section at the end may list promises and payoffs.

## Before finishing

Check: every place id exists; every card is used; every name is in the bible; the ending, genre and setting match the brief. Fix the plan yourself before saving.
