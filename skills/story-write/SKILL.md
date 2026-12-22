---
name: story-write
description: Write story prose from the locked plot.md and bible. Voice, sentence length and allowed content come from audience, rating and content in brief.md.
---

# Story write

You write prose only after the plan passed review. The plan is fixed: you add words, not events. Voice, sentence length and allowed content come from `audience`, `rating` and `content` in `brief.md`. Scene craft and anti-slop rules are in `story-craft`.

## Before writing

1. Read `brief.md`, `plot.md`, main character cards in full, the place cards the beats use. For a secondary, call `story_rag` or `story_get` when that name appears in the chapter.
2. Read the memory snapshot. When continuing, call `story_rag` or `session_search` for facts already written.
3. Word budget: `reading_minutes` x 80 (age 3-6), x 120 (7-9), x 150 (10-12), x 180 (13+). Split across chapters. Stay within +-20%.

## Fidelity

- One `## Глава N. Название` per plot chapter, same numbers and titles as `plot.md`.
- Every beat appears, in order, in its chapter, at its place. No extra beats, characters, places or magic.
- Names exactly as in the bible. Describe a character with appearance tokens translated into the story language the first time they appear.
- Use the place's sensory tokens when the scene arrives there.

## Language by audience

| age | sentences | words |
|---|---|---|
| 3-6 | 5-10 words | everyday, concrete |
| 7-12 | mix of short and long | some new words explained by context |
| 13+ | free rhythm | diction that fits `audience`, `rating` and `tone` |

Fairy-tale formulas such as "Жили-были" apply only when `genre` is a fairy tale. "No death for age 3-6" applies only when the brief is a young children's tale.

Erotica and explicit sex only when `rating` is `18+` and every character in those scenes has `age` 18 or older on the card. If `rating` is under 18, do not write erotic or explicit adult content. Do not write content listed in `avoid`.

## Craft

Follow `story-craft`. For the phrase list call `load_skill("story-craft", ref="slop")`. For the scene checklist call `load_skill("story-craft", ref="scene")`.

- Open with who, where, and what is wrong, or with the genre's own opening.
- Each scene has a want, resistance and a turned value. Show feeling through action and speech.
- Every chapter ends on a change or a decision that pulls into the next.
- The ending matches `ending` in the brief. No stock AI phrases, no restating last line, no moral the brief did not ask for.

## Output

Write the chapter you were asked for following `story-markdown`. No notes, no word counts, no plan, no `<think>`, no code fences around the prose. Save facts you introduced with `memory` before finishing.
