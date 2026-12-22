---
name: location-design
description: Design places that serve plot beats - mood, three senses, setting details from brief.md. Use when writing bible/places/<id>.md or locations.md.
---

# Location design

A place exists only if something happens there. Place count follows `reading_minutes`, cast size and `setting` in `brief.md`. A long ensemble story needs more places than a short tale.

## How many

- Short piece or a young children's tale: 2-4 places.
- Longer story: enough places for the investigation, journey or ensemble, without thin unused cards.
- When `genre` is a fairy tale, a typical route is home -> threshold -> the other world -> home changed.
- Otherwise places come from `setting`: a Victorian workshop, a station, a club, a foggy street.

## Each place needs

1. `name` in the story language. Call `suggest_place_names` if it fits the setting, or invent a name that belongs in `setting`.
2. `mood`: one word in the story language.
3. `sensory`: exactly 3 short tokens, each a different sense. Concrete and drawable.
4. A body of 2-3 lines: what it looks like and what kind of event fits it.
5. Setting details from `setting` must be visible.

## Places and beats

- After the planner locks `plot.md`, every place id must appear in at least one beat.
- A beat may not use a place id that has no card in `bible/places/`.
- Returning to an earlier place is good: show how it changed.

## locations.md (planner deliverable)

Route in beat order, then one block per place. Ids and names copied from the cards.

## Safety from the brief

Danger, violence and intimacy follow `rating`, `content` and `avoid`. A young children's tale keeps danger strange, never gory, with light or a helper nearby.
