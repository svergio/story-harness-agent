---
name: illustration-lock
description: Build image prompts that reuse bible/visual-lock.md tokens verbatim. Default style comes from genre and setting in brief.md.
---

# Illustration lock

Characters drift between pictures when prompts paraphrase them. Copy the locked tokens character for character.

## Inputs

- `brief.md` for `genre`, `setting`, `rating` and `content`.
- `bible/visual-lock.md`: an optional `## style` block and one `## <id>` block per character.
- `bible/places/<id>.md` and `story.md` or `plot.md`.

Never start if `visual-lock.md` is missing or the draft has not passed review.

## Prompt recipe

Order matters. Join parts with `, `:

1. Style tokens from the `style` block, verbatim. If none, derive style from `genre` and `setting`, not a children's-book default.
2. For each character in the picture: the `tokens` line verbatim.
3. Action and pose in plain English.
4. Place name and 1-2 visual sensory tokens in English.
5. Composition: `full body`, `wide shot` or `close-up`.

Max 3 characters per picture.

## Character sheets first

Sheets for all mains. Secondaries only if they appear in a scene prompt. Save under `character-sheets/<id>.png`.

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

Text, letters, logos; real people or brands; any appearance detail that is not in the tokens. Violence, fear and erotic content only as `rating` and `content` allow. Never sexualize a minor.

## Consistency check

Ask the vision model per character id: "Does the image show: <tokens>?" A missing token means regenerate with the same prompt and a new seed.
