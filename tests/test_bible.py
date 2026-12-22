from __future__ import annotations

import pytest

from story_harness import bible
from story_harness.domain import (
    CharacterCard,
    CriticIssue,
    CriticReport,
    Gender,
    PlaceCard,
    PlotBeat,
    PlotChapter,
    PlotPlan,
    Severity,
    Stage,
    StoryBrief,
    Verdict,
)

ALISA = CharacterCard(
    id="alisa",
    name="Алиса",
    role="hero",
    gender=Gender.FEMALE,
    appearance=("small red fox cub", "green knitted scarf", "white tip on the tail: bright"),
    traits=("любопытная", "торопливая"),
    notes="Хочет: вернуть звезду.\nБоится: темноты.",
)
MARFA = CharacterCard(id="marfa", name="Марфа", role="donor", gender=Gender.FEMALE, appearance=("old grey owl", "round brass spectacles"))
FOREST = PlaceCard(
    id="dark-forest",
    name="Дремучий лес",
    description="Ели стоят стеной.",
    mood="тревожное",
    sensory=("пахнет мокрым мхом", "ели скрипят без ветра", "под лапами хрустят шишки"),
)
BURROW = PlaceCard(id="home-burrow", name="Нора под корнями", mood="уютное", sensory=("тёплая солома",))
PLAN = PlotPlan(
    title="Лиса и пропавшая звезда",
    chapters=(
        PlotChapter("Пропажа", (PlotBeat("b1", "home-burrow", "Алиса видит, что звезда погасла."), PlotBeat("b2", "dark-forest", "Алиса уходит в лес."))),
        PlotChapter("Домой", (PlotBeat("b3", "home-burrow", "Звезда снова горит | над норой."),)),
    ),
)


def test_character_card_round_trip(project):
    text = bible.render_character(ALISA)
    assert text.startswith("---\nid: alisa\n")
    assert "\n# Алиса\n" in text
    assert bible.parse_character(text) == ALISA
    assert bible.write_character(project, ALISA) is True
    assert bible.write_character(project, ALISA) is False
    assert project.character_card("alisa").is_file()
    assert bible.read_character(project, "alisa") == ALISA


def test_place_card_round_trip(project):
    assert bible.parse_place(bible.render_place(FOREST)) == FOREST
    assert bible.parse_place(bible.render_place(BURROW)) == BURROW
    assert "beats: []" in bible.render_place(FOREST)
    bible.write_place(project, FOREST)
    bible.write_place(project, BURROW)
    assert bible.read_places(project) == (FOREST, BURROW)


def test_parse_is_lenient_about_llm_shapes():
    text = "---\nid: alisa\nname: Алиса\nrole: hero\ngender: Female\nappearance: small red fox cub, green scarf\n---\n\n# Алиса\n"
    card = bible.parse_character(text)
    assert card.gender is Gender.FEMALE
    assert card.appearance == ("small red fox cub", "green scarf")
    with pytest.raises(ValueError, match="appearance"):
        bible.parse_character("---\nid: alisa\nname: Алиса\nrole: hero\ngender: female\n---\n")


def test_card_file_name_must_match_id(project):
    project.characters_dir.mkdir(parents=True)
    (project.characters_dir / "fox.md").write_text(bible.render_character(ALISA), encoding="utf-8")
    with pytest.raises(ValueError, match="does not match"):
        bible.read_characters(project)


def test_invalid_ids_are_unrepresentable():
    with pytest.raises(ValueError):
        CharacterCard(id="Алиса", name="Алиса", role="hero", gender=Gender.FEMALE, appearance=("fox",))
    with pytest.raises(ValueError):
        CharacterCard(id="alisa", name="Алиса", role="hero", gender=Gender.FEMALE, appearance=())
    with pytest.raises(ValueError):
        PlotBeat("b1", "../escape", "x")
    with pytest.raises(ValueError, match="duplicate"):
        PlotPlan("t", (PlotChapter("a", (PlotBeat("b1", "x", "s"), PlotBeat("b1", "y", "s"))),))


def test_visual_lock_contains_every_token_verbatim(project):
    bible.write_character(project, ALISA)
    bible.write_character(project, MARFA)
    assert bible.write_visual_lock(project, style=("children's book illustration", "soft watercolor")) is True
    assert bible.write_visual_lock(project, style=("children's book illustration", "soft watercolor")) is False
    text = project.visual_lock.read_text(encoding="utf-8")
    for card in (ALISA, MARFA):
        assert f"- tokens: {bible.prompt_tokens(card)}\n" in text
        for token in card.appearance:
            assert token in text
    locked = bible.read_visual_lock(project)
    assert locked == {
        "style": "children's book illustration, soft watercolor",
        "alisa": "small red fox cub, green knitted scarf, white tip on the tail: bright",
        "marfa": "old grey owl, round brass spectacles",
    }


def test_plot_round_trip_and_place_links(project):
    text = bible.render_plot(PLAN)
    assert "## Глава 1. Пропажа\n\n- b1 | home-burrow | Алиса видит" in text
    assert bible.parse_plot(text) == PLAN
    assert bible.parse_plot(text + "\n## Заметки\n\n- обещание: вернуться до рассвета\n") == PLAN
    assert PLAN.unknown_places((BURROW,)) == ("dark-forest",)
    assert PLAN.unused_places((BURROW, FOREST, PlaceCard(id="sky", name="Небо"))) == ("sky",)

    bible.write_plot(project, PLAN)
    bible.write_place(project, FOREST)
    bible.write_place(project, BURROW)
    assert set(bible.sync_place_beats(project)) == {"dark-forest", "home-burrow"}
    assert bible.sync_place_beats(project) == ()
    assert bible.read_place(project, "home-burrow").beats == ("b1", "b3")
    bible.write_locations(project)
    locations = project.locations.read_text(encoding="utf-8")
    assert "Маршрут: home-burrow -> dark-forest -> home-burrow" in locations
    assert "## dark-forest: Дремучий лес\n\n- beats: b2" in locations


def test_plot_parse_errors_point_at_lines():
    with pytest.raises(ValueError, match="line 5"):
        bible.parse_plot("# T\n\n## Глава 1. A\n\n- b1 dark-forest no pipes\n")
    with pytest.raises(ValueError, match="expected chapter 2"):
        bible.parse_plot("# T\n\n## Глава 1. A\n\n- b1 | x | s\n\n## Глава 3. C\n\n- b2 | x | s\n")


def test_brief_round_trip(project):
    brief = StoryBrief(
        prompt="Сказка про лисёнка.",
        age=6,
        reading_minutes=5,
        tone="тёплый",
        heroes=("лисёнок", "сова"),
        ending="счастливый",
        audience="ребёнок 6 лет",
        rating="0+",
        genre="сказка",
        setting="сказочный лес",
        content="без эротики",
        cast_mains=2,
        cast_supporting=0,
    )
    assert bible.parse_brief(bible.render_brief(brief)) == brief
    bible.write_brief(project, StoryBrief(prompt="Про ежа."))
    assert bible.read_brief(project).missing_fields() == (
        "audience",
        "age",
        "rating",
        "genre",
        "setting",
        "reading_minutes",
        "tone",
        "heroes",
        "cast_mains",
        "cast_supporting",
        "ending",
        "content",
    )


def test_adult_brief_round_trip():
    brief = StoryBrief(
        prompt="Детектив про агентов.",
        age=30,
        reading_minutes=40,
        tone="напряжённый",
        heroes=("агент", "агентка"),
        ending="дело раскрыто",
        audience="взрослый 18+",
        rating="18+",
        genre="любовный детектив",
        setting="викторианский стимпанк",
        content="эротика",
        avoid=("несовершеннолетние",),
        cast_mains=2,
        cast_supporting=4,
    )
    parsed = bible.parse_brief(bible.render_brief(brief))
    assert parsed == brief
    assert "target_words: 7200" in bible.render_brief(brief)


def test_critic_report_round_trip_and_targets():
    report = CriticReport(
        Stage.DRAFT,
        (
            CriticIssue(Severity.MINOR, "plot.md", "Нет причины уйти ночью.", "Алиса уходит в лес"),
            CriticIssue(Severity.BLOCKER, "draft.md", "Орла нет в плане.", "и тут прилетел орёл"),
        ),
    )
    parsed = bible.parse_critic(bible.render_critic(report), Stage.DRAFT)
    assert [i.severity for i in parsed.issues] == [Severity.BLOCKER, Severity.MINOR]
    assert parsed.issues[0] == report.issues[1]
    assert parsed.blocking
    llm = '1. [Major] `bible/characters/alisa.md` | «Алиса сказал» | Неверный род.\nпросто текст\n'
    (issue,) = bible.parse_critic(llm, Stage.PLAN).issues
    assert (issue.severity, issue.target, issue.quote) == (Severity.MAJOR, "bible/characters/alisa.md", "Алиса сказал")
    assert not bible.parse_critic(bible.render_critic(CriticReport(Stage.PLAN)), Stage.PLAN).issues


def test_verdict_parse():
    ok = bible.parse_verdict('<think>x</think>{"verdict": "pass", "score": 8.5, "reasons": ["ровный план"]}', Stage.PLAN)
    assert ok.passed and ok.score == 8.5 and ok.reasons == ("ровный план",)
    bad = bible.parse_verdict("Всё хорошо, пропускаю.", Stage.DRAFT)
    assert bad.verdict is Verdict.FAIL and bad.stage is Stage.DRAFT


def test_slug_id_transliterates():
    assert bible.slug_id("Дремучий лес") == "dremuchiy-les"
    assert bible.slug_id("Алиса") == "alisa"
    with pytest.raises(ValueError):
        bible.slug_id("!!!")


def test_project_meta_updates_are_idempotent(project):
    assert bible.read_meta(project) == {}
    assert bible.update_meta(project, faker_seed=7) is True
    assert bible.update_meta(project, faker_seed=7) is False
    bible.update_meta(project, title="Лиса")
    assert bible.read_meta(project) == {"faker_seed": 7, "title": "Лиса"}
