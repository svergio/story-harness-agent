---
name: story-memory
description: Keep continuity across runs with the memory tool (MEMORY.md facts, USER.md reader prefs), story_rag and session_search. Use before continuing a long tale and after introducing a fact.
---

# Story memory

Three stores. Bible files win over all of them when they disagree.

| store | tool | holds |
|---|---|---|
| `memory/MEMORY.md` | `memory` target `memory` | continuity facts, ~2200 chars |
| `memory/USER.md` | `memory` target `user` | reader preferences, ~1400 chars |
| story index | `story_rag`, `story_grep`, `story_get` | full text of brief, plot, bible, drafts |
| run archive | `session_search` | what earlier agent runs said and decided |

The memory snapshot is already in your instructions at run start. Read it before planning or writing.

## What to save in MEMORY.md

One fact per entry, short, prefixed by a tag:

- `[name] alisa = Алиса, female, лисичка` - id, name, gender, species.
- `[object] перо-фонарик: у Алисы с b3, светит в темноте`
- `[promise] b2: Алиса обещала маме вернуться до рассвета -> выполнить в b5`
- `[knows] Алиса знает, где звезда, с b4; мама не знает до b5`
- `[place] dark-forest: ели скрипят без ветра`

## What to save in USER.md

Reader facts from the interview: age, child's name if given, favourite animals, fears to avoid, preferred length and tone.

## Rules

- Save right after you introduce the fact, not at the end.
- Before `add`, check the snapshot: if a similar entry exists, `replace` it (old_text = a unique substring) instead of adding a duplicate.
- When memory is near the cap, `remove` facts already settled in finished chapters.
- Never store prose, plans or whole cards; store pointers and facts.
- Before writing chapter N > 1: `story_rag` for the last chapter's ending and open promises; `session_search` for the latest critic and reviewer reasons for this story.
- If memory contradicts a bible file, trust the file and `replace` the memory entry.
