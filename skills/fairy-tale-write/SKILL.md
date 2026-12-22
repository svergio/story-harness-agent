---
name: fairy-tale-write
description: Write the tale prose into draft.md from the locked plot.md and bible - one chapter per plot chapter, names and looks from the bible, length and vocabulary for the age.
---

# Fairy-tale write

You write prose only after the plan passed review. The plan is fixed: you add words, not events.

## Before writing

1. Read `brief.md` (language, age, reading_minutes, tone, ending), `plot.md`, every `bible/characters/*.md`, the place cards the beats use.
2. Read the memory snapshot in your instructions. When continuing a long draft, call `story_rag` or `session_search` for facts already written.
3. Compute the word budget: reading_minutes x 80 (age 3-6), x 120 (7-9), x 150 (10-12). Split it across chapters by beat count. Stay within +-15%.

## Fidelity

- One `## Глава N. Название` per plot chapter, same numbers and titles as `plot.md`.
- Every beat appears, in order, in its chapter, at its place. No extra beats, characters, places or magic.
- Names exactly as in the bible, with correct grammatical gender. Describe a character with their appearance tokens translated into the story language, the first time they appear; later, one detail is enough.
- Use the place's sensory tokens when the scene arrives there: at least one per place.

## Language by age

| age | sentences | words | dialogue |
|---|---|---|---|
| 3-6 | 5-10 words, one idea each | everyday, concrete; repeat key phrases | short lines, sound words (тук-тук) |
| 7-9 | up to 15 words, mix short and long | some new words explained by context | characters show who they are by how they speak |
| 10-12 | free rhythm | richer, figurative, still clear | subtext allowed |

Russian folk colour is welcome in moderation: Жили-были, долго ли коротко ли, three repetitions, a closing line (И стали они жить-поживать...). One formula per tale part, not every paragraph.

## Craft

- Open with who, where, and what is wrong in the first three sentences.
- Show feeling through action and speech: "Алиса прижала уши", not "Алисе было страшно".
- Every chapter ends on a change or a small question that pulls into the next.
- The hero solves the main problem by their own action and the earned gift. No adult or coincidence does it for them.
- The ending matches `ending` in the brief. A lesson is shown by what happens, at most one sentence says it aloud.
- Age 3-6: no death, no gore, no lasting fear; danger turns safe within the same chapter.

## Output

Write the whole tale to `draft.md` (or the one chapter you were asked for) following `story-markdown`:

```markdown
# Лиса и пропавшая звезда

## Глава 1. Пропажа

Жила-была в норе под старой сосной лисичка Алиса...
```

No notes, no word counts, no plan, no `<think>`, no code fences around the prose. Save facts you introduced (an object, a promise, who knows what) with `memory` before finishing.
