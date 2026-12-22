---
name: illustration-lock
description: Build image prompts that reuse bible/visual-lock.md tokens verbatim, so every character looks the same in every picture. Use for character sheets and scene illustrations.
---

# Illustration lock

Characters drift between pictures when prompts paraphrase them. The cure: copy the locked tokens character for character.

## Inputs

- `bible/visual-lock.md`: an optional `## style` block and one `## <id>` block per character, each with a `- tokens: ...` line.
- `bible/places/<id>.md` for the scene background; `story.md` or `plot.md` for what happens.

Never start if `visual-lock.md` is missing or the draft has not passed review.

## Prompt recipe

Order matters. Join parts with `, `:

1. Style tokens from the `style` block, verbatim. If none: `children's book illustration, soft watercolor, warm light`.
2. For each character in the picture: the `tokens` line verbatim. Never translate, shorten, reorder or add adjectives inside it.
3. Action and pose: 3-8 plain English words (`holding a glowing feather`, `looking up at the sky`).
4. Place: the place name translated to English plus 1-2 visual sensory tokens translated (`dark fir forest, mossy ground`).
5. Composition: `full body`, `wide shot` or `close-up`.

Max 3 characters per picture. Everything except the verbatim tokens is in English.

## Character sheets first

One sheet per main character before any scene: style + tokens + `character sheet, front view, side view, plain white background`. Save under `character-sheets/<id>.png`.

## Scene prompts file: illustrations/prompts.md

```markdown
# Illustration prompts

## ch1-1

- chapter: 1
- characters: alisa
- place: home-burrow
- prompt: children's book illustration, soft watercolor, warm light, small red fox cub, green knitted scarf, white tip on the tail, looking up at an empty night sky, burrow under pine roots, wide shot
```

- One block per picture, id `ch<chapter>-<n>`, 1-2 pictures per chapter.
- `characters` lists ids; each listed id's tokens line must appear in `prompt` exactly.

## Forbidden in prompts

Text, letters, logos; violence or fear beyond the brief's age; real people or brands; any appearance detail that is not in the tokens (no new hats, colours or accessories).

## Consistency check

When a vision model checks a picture, ask it per character id: "Does the image show: <tokens>?" A missing token means regenerate with the same prompt and a new seed, never a reworded prompt.
