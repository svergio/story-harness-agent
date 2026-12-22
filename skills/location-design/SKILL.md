---
name: location-design
description: Design fairy-tale places that serve plot beats - mood, three senses, thresholds, journey order. Use when writing bible/places/<id>.md or locations.md.
---

# Location design

A place exists only if something happens there. Fewer, stronger places beat many thin ones.

## How many

- Age 3-6 or up to 5 minutes: 2-3 places.
- Age 7-12 or longer: 3-5 places.
- Typical fairy-tale route: home (safe, something is missing) -> threshold (edge of forest, bridge, gate) -> the other world (forest, sea, kingdom, sky) -> home changed.

## Each place needs

1. `name` in the story language. Call `suggest_place_names` if available, or build "adjective + noun": Туманная река, Звёздная поляна. Avoid real cities.
2. `mood`: one word in the story language. Contrast neighbours: cosy -> eerie -> bright.
3. `sensory`: exactly 3 short tokens, each a different sense (sight, sound, smell, touch, taste). Concrete and drawable: "ели скрипят без ветра", not "атмосфера тайны".
4. A body of 2-3 lines: what it looks like and what kind of event fits it (test, chase, rescue, reward).
5. A rule or a danger the plot can use: the bridge creaks under liars, the river takes whatever is dropped.

## Places and beats

- After the planner locks `plot.md`, every place id must appear in at least one beat. A place with no beat is cut, not kept "for colour".
- A beat may not use a place id that has no card in `bible/places/`.
- Returning to an earlier place is good: show how it changed (home is warm again, the star is back).

## locations.md (planner deliverable)

Route in beat order, then one block per place. Ids and names copied from the cards:

```markdown
# Места

Маршрут: home-burrow -> dark-forest -> star-meadow -> home-burrow

## home-burrow: Нора под корнями

- beats: b1, b6
- mood: уютное
- role: дом, где чего-то не хватает

## dark-forest: Дремучий лес

- beats: b2, b3
- mood: тревожное
- role: испытание
```

## Age safety

For ages 3-6 a scary place is "dark and strange", never gory or hopeless; there is always light or a helper nearby. Older readers may get real danger, resolved by the end.
