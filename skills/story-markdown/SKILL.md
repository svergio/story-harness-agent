---
name: story-markdown
description: Markdown rules for every story file - headings, lists, YAML frontmatter, links, clean prose, and the story output shape (# Title, ## Глава N. ...). Adapted from obsidian-markdown (MIT).
---

# Story Markdown

Every file in the story folder is plain CommonMark with optional YAML frontmatter. It must render cleanly as-is and be parseable by the harness.

## Frontmatter

Only bible cards and `brief.md` have frontmatter. It is the very first thing in the file:

```yaml
---
id: alisa
name: Алиса
appearance:
  - small red fox cub
  - green knitted scarf
---
```

- Opening `---` on line 1, closing `---` on its own line, one blank line after.
- `key: value` with lowercase keys from the file contract. No extra keys, no renamed keys.
- Lists as YAML lists, one `  - item` per line. Empty list: `beats: []`.
- Quote a value with `"..."` if it contains `:`, `#`, or starts with `[`, `{`, `-`, `*`.
- Numbers unquoted (`age: 6`), text unquoted unless the rule above applies.

## Headings

- Exactly one `# Title` per file, right after frontmatter.
- `##` for sections, `###` rarely. Never skip a level. No trailing `#`, no bold or links inside headings.
- One blank line before and after each heading.

## Lists and tables

- `- ` for bullets, `1. ` for ordered lists. One item per line; continuation lines indented two spaces.
- Leave a blank line before a list or table that follows a paragraph, otherwise it renders as text.
- Tables only in plan or report files, never in story prose.

## Links

- Point at other story files with relative Markdown links: `[Алиса](bible/characters/alisa.md)`. Ids in plain text are fine too.
- No wikilinks (`[[...]]`), no embeds (`![[...]]`), no URLs inside story prose.

## Clean prose

- Paragraphs separated by one blank line. No hard wraps inside a paragraph.
- Russian dialogue: a new paragraph starting with an em dash, `— Кто там? — спросила Алиса.` Never a `-` list marker for dialogue. Other languages use their own quotation style; keep one style per file.
- `*italic*` for a whispered word or a sound, at most a few per chapter. No bold in prose.
- No HTML, no comments, no emoji, no decorative separators except a single `---` line for a scene break.

## Story output: draft.md and story.md

```markdown
# Лиса и пропавшая звезда

## Глава 1. Пропажа

Жила-была в норе под старой сосной лисичка Алиса.

## Глава 2. Сова

...
```

- First line is `# <title from plot.md>`.
- Chapters are `## Глава N. Название` (N from 1, no gaps), in another language the same pattern with its word for chapter.
- Only the tale. No preface, plan, notes, word counts, "Конец работы", questions to the reader of the file, or explanations of what you did.
- Never output `<think>` blocks or reasoning.
- Never wrap the document in a code fence. The file starts with `#`, not with ```.
- A closing formula as the last paragraph is fine; nothing after it.
