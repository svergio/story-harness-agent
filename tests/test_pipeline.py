from __future__ import annotations

import json
from typing import Any

import pytest
from story_fake import ADULT_BRIEF, BRIEF, CHAPTERS, FIXED_PLOT, PLAN_CRITIC, ExplodingChat, FakeImages, StoryFake, character_card

from story_harness import bible
from story_harness.decisions import DecisionsClient
from story_harness.domain import Stage
from story_harness.pipeline import (
    PipelineStage,
    Runtime,
    Status,
    create_project,
    current_state,
    draft_problems,
    open_project,
    plan_problems,
    run_all,
    run_plan,
    run_write,
)
from story_harness.tools import write_allowed

SEED = "короткая сказка про лису"
PLAN_FILES = ("brief.md", "bible/characters/alisa.md", "bible/places/dark-forest.md", "bible/visual-lock.md", "plot.md", "locations.md", "critic/plan.md")
FAIL = {"verdict": "fail", "score": 4, "reasons": ["plot.md: нет причины уйти"]}


class Recorder:
    def __init__(self, project) -> None:
        self.project = project
        self.events: list[dict[str, Any]] = []
        self.at_writer_start: list[dict[str, bool]] = []
        self.story_at_verdict: list[bool] = []

    def __call__(self, event: dict[str, Any]) -> None:
        self.events.append(event)
        root = self.project.root
        if event["event"] == "stage_start" and event["stage"] == "writer":
            self.at_writer_start.append({"chapters": (root / "chapters").exists(), **{f: (root / f).is_file() for f in PLAN_FILES}})
        if event["event"] == "verdict" and event["gate"] == "draft":
            self.story_at_verdict.append(self.project.story.exists())

    def stages(self, kind: str = "stage_start") -> list[str]:
        return [e["stage"] for e in self.events if e["event"] == kind]

    def of(self, kind: str) -> list[dict[str, Any]]:
        return [e for e in self.events if e["event"] == kind]


@pytest.fixture
def start(config, tmp_path):
    def build(fake: Any, cfg=None, decisions: DecisionsClient | None = None, **kwargs: Any):
        cfg = cfg or config
        project = create_project(cfg, SEED)
        recorder = Recorder(project)
        runtime = Runtime(
            config=cfg,
            chat_factory=fake.factory,
            services={"mcp_tools": (), **kwargs.pop("services", {})},
            skills_root=tmp_path / "skills",
            decisions=decisions or DecisionsClient(None),
            on_event=recorder,
            **kwargs,
        )
        return project, runtime, recorder

    return build


def test_write_scope_patterns_match_one_folder_level():
    scope = ("bible/characters/*.md", "plot.md")
    assert write_allowed("bible/characters/alisa.md", scope) and write_allowed("plot.md", scope)
    assert not write_allowed("bible/characters/x/alisa.md", scope)
    assert not write_allowed("bible/places/alisa.md", scope)
    assert not write_allowed("bible/characters/alisa.txt", scope)


def test_create_project_slug_seed_and_resume(config):
    project = create_project(config, SEED)
    assert project.slug == "korotkaya-skazka-pro-lisu"
    assert project.root == config.runtime.stories_dir / project.slug
    meta = bible.read_meta(project)
    assert meta["prompt"] == SEED and isinstance(meta["faker_seed"], int)
    assert project.faker_seed == meta["faker_seed"]
    again = create_project(config, SEED)
    assert again.slug == project.slug and again.faker_seed == project.faker_seed
    assert create_project(config, SEED + "!").slug == "korotkaya-skazka-pro-lisu-2"


def test_happy_path_plans_before_prose_and_writes_story(start):
    fake = StoryFake()
    project, runtime, rec = start(fake)
    state = run_all(project, runtime)

    assert state.status is Status.DONE and state.stage is None
    assert rec.stages() == [
        "interview", "cast", "locator", "planner", "plan_critic", "plan_fixer", "plan_review",
        "writer", "writer", "draft_critic", "draft_fixer", "draft_review", "story",
    ]
    assert rec.at_writer_start[0] == {"chapters": False, **{f: True for f in PLAN_FILES}}
    root = project.root
    plan_mtime = max((root / f).stat().st_mtime_ns for f in PLAN_FILES)
    chapter_mtime = min(p.stat().st_mtime_ns for p in (root / "chapters").glob("*.md"))
    assert plan_mtime <= chapter_mtime

    assert bible.parse_critic((root / "critic/plan.md").read_text(encoding="utf-8"), Stage.PLAN).issues[0].target == "plot.md"
    assert project.plot.read_text(encoding="utf-8") == FIXED_PLOT
    assert bible.read_place(project, "dark-forest").beats == ("b2", "b3")
    assert "Маршрут: home-burrow -> dark-forest -> home-burrow" in project.locations.read_text(encoding="utf-8")

    story = project.story.read_text(encoding="utf-8")
    assert story == project.draft.read_text(encoding="utf-8")
    assert story.startswith("# Лиса и пропавшая звезда\n")
    assert "## Глава 1. Пропажа" in story and "## Глава 2. Сова" in story
    names = [card.name for card in bible.read_characters(project)]
    assert names and all(name in story for name in names)
    assert [e["gate"] for e in rec.of("verdict")] == ["plan", "draft"]
    assert open_project(runtime.config, project.slug).draft_verdict.passed
    assert rec.of("stage_skip")[0]["stage"] == "illustrator"
    assert rec.of("pipeline_end")[-1]["status"] == "done"


def test_fixer_writes_only_the_file_the_critic_named(start):
    fake = StoryFake()
    project, runtime, _ = start(fake)
    run_plan(project, runtime)

    fixer = next(call for call in fake.calls if call.role == "fixer")
    assert fixer.scope == "plot.md"
    results = dict((content.split(" ", 1)[0], content) for role, content in fake.tool_results if role == "fixer")
    assert results["edited"].startswith("edited plot.md")
    assert "TOOL_ERROR: PermissionError" in results["TOOL_ERROR:"] and "dark-forest" in results["TOOL_ERROR:"]
    assert "invented" not in bible.read_place(project, "dark-forest").description
    assert project.plot.read_text(encoding="utf-8") == FIXED_PLOT


def test_roles_have_their_own_prompts_and_only_interviewer_can_ask(start):
    fake = StoryFake()
    project, runtime, _ = start(fake, ask_user=lambda question: "6 лет")
    run_all(project, runtime)

    for call in fake.calls:
        assert ("ask_user" in call.tools) is (call.role == "interviewer")
    assert next(c for c in fake.calls if c.role == "reviewer").scope == ""


def test_non_interactive_interviewer_never_gets_ask_user(start):
    fake = StoryFake()
    project, runtime, _ = start(fake)
    run_plan(project, runtime)

    interviewer = fake.calls[0]
    assert interviewer.role == "interviewer" and "ask_user" not in interviewer.tools
    assert SEED in interviewer.task and "Non-interactive" in interviewer.task


def test_plan_failing_twice_stops_before_any_prose(start):
    fake = StoryFake(plan_verdicts=[FAIL, FAIL])
    project, runtime, rec = start(fake)
    state = run_all(project, runtime)

    assert state.status is Status.PLAN_FAILED
    assert state.plan_reviews == 2 and "plot.md: нет причины уйти" in state.reasons
    assert fake.roles().count("planner") == 2
    assert "нет причины уйти" in [c for c in fake.calls if c.role == "planner"][1].task
    assert rec.of("loop_back")[0]["to"] == "planner"
    assert (project.root / "critic/plan.round-1.md").is_file()
    assert "writer" not in fake.roles()
    assert not (project.root / "chapters").exists() and not project.story.exists() and not project.draft.exists()
    assert current_state(project, runtime.config).status is Status.PLAN_FAILED

    again = Runtime(config=runtime.config, chat_factory=ExplodingChat().factory, decisions=DecisionsClient(None), services={"mcp_tools": ()})
    assert run_all(project, again).status is Status.PLAN_FAILED
    assert run_write(project, again).status is Status.BLOCKED


def test_writer_is_blocked_until_plan_review_passes(start):
    fake = StoryFake()
    project, runtime, rec = start(fake)
    state = run_write(project, runtime)

    assert state.status is Status.BLOCKED and state.stage is PipelineStage.WRITER
    assert fake.calls == [] and not (project.root / "chapters").exists()
    assert current_state(project, runtime.config).stage is PipelineStage.INTERVIEW

    planned = run_plan(project, runtime)
    assert planned.status is Status.PLANNED and planned.project.can_write()
    assert current_state(project, runtime.config).stage is PipelineStage.WRITER
    assert not (project.root / "chapters").exists()
    assert run_write(project, runtime).status is Status.DONE
    assert project.story.is_file()


def test_draft_fail_then_pass_writes_story_only_after_pass(start):
    critic = '# Критика: черновик\n\n1. [major] chapters/chapter-02.md | "Звезда снова зажглась" | Нет выбора героини.\n'
    fake = StoryFake(
        draft_verdicts=[{"verdict": "fail", "score": 5, "reasons": ["draft.md: Глава 2 без выбора героини"]}],
        draft_critics=[critic],
        draft_fix={"chapters/chapter-02.md": CHAPTERS[2] + " Алиса решила сама."},
    )
    project, runtime, rec = start(fake)
    state = run_all(project, runtime)

    assert state.status is Status.DONE and state.draft_reviews == 2
    assert rec.story_at_verdict == [False, False]
    assert [e["verdict"] for e in rec.of("verdict") if e["gate"] == "draft"] == ["fail", "pass"]
    loop_back = rec.of("loop_back")[0]
    assert (loop_back["gate"], loop_back["to"], loop_back["round"]) == ("draft", "writer", 2)
    assert rec.stages().index("story") > rec.stages().index("draft_review")
    fixer = next(c for c in fake.calls if c.role == "fixer" and c.scope.startswith("chapters/"))
    assert fixer.scope == "chapters/chapter-02.md"
    assert any(role == "fixer" and content.startswith("edited chapters/chapter-02.md") for role, content in fake.tool_results)
    writers = [c for c in fake.calls if c.role == "writer"]
    assert [("Revision" in c.task, "chapter-02" in c.task) for c in writers] == [(False, False), (False, True), (True, True)]
    assert "Глава 2 без выбора героини" in writers[-1].task
    story = project.story.read_text(encoding="utf-8")
    assert "Алиса больше не боится." in story
    assert story == project.draft.read_text(encoding="utf-8")
    assert (project.root / "critic/draft.round-1.md").is_file()


def test_story_is_not_written_while_draft_fails(start, config):
    cfg = config.model_copy(update={"pipeline": config.pipeline.model_copy(update={"draft_rounds": 2})})
    fake = StoryFake(draft_verdicts=[{"verdict": "fail", "reasons": ["draft.md: плохо"]}] * 2)
    project, runtime, _ = start(fake, cfg)
    state = run_all(project, runtime)

    assert state.status is Status.DRAFT_FAILED
    assert project.draft.is_file() and not project.story.exists()
    assert sum(1 for c in fake.calls if c.role == "writer" and "Revision" in c.task) == 2


def test_critic_replan_returns_the_tale_to_the_planner(start):
    fake = StoryFake(draft_critics=['# Критика: черновик\n\n1. [replan] plot.md | "Алиса уходит в лес" | Сюжет слабый: нет причины уходить. Планировщик должен дать причину.\n'])
    project, runtime, rec = start(fake)
    assert run_all(project, runtime).status is Status.DONE
    assert rec.of("loop_back")[0]["to"] == "planner"
    assert fake.roles().count("planner") == 2
    assert project.story.is_file()


def test_draft_length_outside_the_brief_is_a_problem(start):
    project, runtime, _ = start(StoryFake())
    assert run_all(project, runtime).status is Status.DONE
    project.draft.write_text(project.draft.read_text(encoding="utf-8") + (" слово" * 400), encoding="utf-8")
    problems = draft_problems(project)
    assert problems and "words" in problems[0]


def test_partial_places_do_not_finish_the_locator(start):
    project, runtime, _ = start(StoryFake())
    run_plan(project, runtime)
    project.plot.unlink()
    (project.root / "locations.md").unlink()
    meta = project.meta
    data = json.loads(meta.read_text(encoding="utf-8"))
    data.get("pipeline", {}).pop("locator_done", None)
    meta.write_text(json.dumps(data), encoding="utf-8")
    assert current_state(open_project(runtime.config, project.slug), runtime.config).stage is PipelineStage.LOCATOR


def test_rerun_after_completion_does_nothing_new(start):
    project, runtime, _ = start(StoryFake())
    run_all(project, runtime)
    before = {p: p.stat().st_mtime_ns for p in project.root.rglob("*.md")}

    events: list[dict[str, Any]] = []
    again = Runtime(config=runtime.config, chat_factory=ExplodingChat().factory, decisions=DecisionsClient(None), services={"mcp_tools": ()}, on_event=events.append)
    state = run_all(project, again)

    assert state.status is Status.DONE
    assert not [e for e in events if e["event"] == "stage_start"]
    assert {p: p.stat().st_mtime_ns for p in project.root.rglob("*.md")} == before
    assert current_state(project, runtime.config).status is Status.DONE


def test_resume_picks_up_from_first_missing_artifact(start):
    project, runtime, _ = start(StoryFake())
    run_all(project, runtime)
    (project.root / "chapters/chapter-02.md").unlink()
    project.story.unlink()

    fake = StoryFake()
    resumed = Runtime(config=runtime.config, chat_factory=fake.factory, decisions=DecisionsClient(None), services={"mcp_tools": ()})
    assert run_all(project, resumed).status is Status.DONE
    assert fake.roles() == ["writer"]
    assert project.story.is_file()


class GateChat:
    def __init__(self, choice: str) -> None:
        self.choice = choice

    def factory(self, model: str, **kwargs: Any) -> GateChat:
        return self

    def invoke(self, messages: list[Any]) -> Any:
        from langchain_core.messages import AIMessage

        return AIMessage(content=f'{{"choice": "{self.choice}", "confidence": 0.9, "reason": "только мелочи"}}')


@pytest.mark.parametrize(("decisions", "fixer_runs"), [(DecisionsClient("nemotron-decision", chat_factory=GateChat("skip").factory), False), (DecisionsClient(None), True)])
def test_decisions_gate_can_skip_fixer_for_minor_issues(start, decisions, fixer_runs):
    fake = StoryFake(plan_critic=PLAN_CRITIC.replace("[major]", "[minor]"))
    project, runtime, rec = start(fake, decisions=decisions)
    assert run_plan(project, runtime).status is Status.PLANNED

    assert ("fixer" in fake.roles()) is fixer_runs
    fixer_end = next(e for e in rec.of("stage_end") if e["stage"] == "plan_fixer")
    assert ("skipped" in fixer_end) is not fixer_runs
    assert any(e.get("choice") == "skip" for e in rec.of("gate_hint")) is not fixer_runs


class QuestionGate:
    def __init__(self, answers: dict[str, str], confidence: float = 0.9) -> None:
        self.answers = answers
        self.confidence = confidence
        self.questions: list[str] = []

    def factory(self, model: str, **kwargs: Any) -> QuestionGate:
        return self

    def invoke(self, messages: list[Any]) -> Any:
        from langchain_core.messages import AIMessage

        question = messages[1].content
        self.questions.append(question)
        choice = "pass"
        for needle, value in self.answers.items():
            if needle in question:
                choice = value
                break
        return AIMessage(content=json.dumps({"choice": choice, "confidence": self.confidence, "reason": choice}))


def test_decisions_gate_rewrites_a_brief_that_does_not_match_the_request(start):
    fake = StoryFake()
    gate = QuestionGate({"brief.md match": "fail"})
    seen = {"n": 0}

    def invoke(messages):
        from langchain_core.messages import AIMessage

        question = messages[1].content
        gate.questions.append(question)
        if "brief.md match" in question:
            seen["n"] += 1
            choice = "fail" if seen["n"] == 1 else "pass"
        elif "uncensored" in question:
            choice = "no"
        elif "pass review" in question:
            choice = "pass"
        else:
            choice = "fix"
        return AIMessage(content=json.dumps({"choice": choice, "confidence": 0.9, "reason": choice}))

    gate.invoke = invoke  # type: ignore[method-assign]
    project, runtime, rec = start(fake, decisions=DecisionsClient("nemotron-decision", chat_factory=gate.factory))
    assert run_plan(project, runtime).status is Status.PLANNED
    interviewers = [call for call in fake.calls if call.role == "interviewer"]
    assert any("rejected" in call.task for call in interviewers)
    assert project.brief.is_file()


def test_harness_problems_fail_review_without_calling_the_reviewer(start, config):
    project, runtime, rec = start(StoryFake())
    assert run_plan(project, runtime).status is Status.PLANNED
    project.plot.write_text("broken plot\n", encoding="utf-8")
    bible.update_meta(project, plan_verdict=None)
    fake = StoryFake()
    cfg = config.model_copy(update={"pipeline": config.pipeline.model_copy(update={"plan_rounds": 1})})
    again = Runtime(config=cfg, chat_factory=fake.factory, decisions=DecisionsClient(None), services={"mcp_tools": ()})
    state = run_plan(project, again)
    assert state.status is Status.PLAN_FAILED
    assert "reviewer" not in fake.roles()
    assert any("plot.md" in reason for reason in state.reasons)


def test_decisions_gate_can_fail_review_without_the_reviewer(start):
    fake = StoryFake()
    gate = QuestionGate({"pass review": "fail", "brief.md match": "pass", "uncensored": "no", "minor critic": "fix"})
    project, runtime, rec = start(fake, decisions=DecisionsClient("nemotron-decision", chat_factory=gate.factory))
    state = run_plan(project, runtime)
    assert state.status is Status.PLAN_FAILED
    assert "reviewer" not in fake.roles()
    assert any(e.get("choice") == "fail" for e in rec.of("gate_hint"))


def test_decisions_gate_can_route_an_unmarked_request_to_uncensored_models(start):
    fake = StoryFake()
    gate = QuestionGate({"uncensored": "yes", "brief.md match": "pass", "pass review": "pass", "minor critic": "fix"})
    project, runtime, _ = start(fake, decisions=DecisionsClient("nemotron-decision", chat_factory=gate.factory))
    assert run_all(project, runtime).status is Status.DONE
    assert "qwen4-35b-uncensored" in fake.models
    assert "inkling-2-mini-uncensored" in fake.models


def test_illustrator_writes_prompts_then_images_when_enabled(start, config):
    pipeline = config.pipeline.model_copy(update={"images": True, "vision_check": False})
    enabled = config.model_copy(update={"pipeline": pipeline})
    fake, images = StoryFake(), FakeImages()
    project, runtime, rec = start(fake, cfg=enabled, services={"image_client": images})
    assert run_all(project, runtime).status is Status.DONE

    assert rec.stages()[-2:] == ["illustrator", "images"]
    assert (project.root / "illustrations/prompts.md").is_file()
    assert fake.models[-1] == "inkling-2-mini"
    assert not rec.of("stage_skip")
    assert sorted(p.name for p in project.character_sheets_dir.glob("*.png")) == ["alisa.png", "marfa.png"]
    assert (project.illustrations_dir / "01.png").is_file()
    assert [e["kind"] for e in rec.of("image")] == ["sheet", "sheet", "scene"]
    assert {call["model"] for call in images.calls} == {"qwen-image-turbo"}


@pytest.mark.parametrize("update", [{"models": {"image": None}, "pipeline": {"images": True}}, {"pipeline": {"images": False}}])
def test_illustrator_and_images_skip_without_image_model_or_when_off(start, config, update):
    cfg = config.model_copy(
        update={
            "models": config.models.model_copy(update=update.get("models", {})),
            "pipeline": config.pipeline.model_copy(update=update["pipeline"]),
        }
    )
    images = FakeImages()
    project, runtime, rec = start(StoryFake(), cfg=cfg, services={"image_client": images})
    assert run_all(project, runtime).status is Status.DONE
    assert [e["stage"] for e in rec.of("stage_skip")] == ["illustrator", "images"]
    assert "images are disabled" in rec.of("stage_skip")[1]["reason"]
    assert not (project.root / "illustrations").exists() and not project.character_sheets_dir.exists()
    assert images.calls == []


def test_adult_brief_writes_story_and_reviewer_sees_digest(config, tmp_path):
    fake = StoryFake(brief=ADULT_BRIEF)
    project = create_project(config, "детектив 18+ эротика викторианский стимпанк")
    runtime = Runtime(
        config=config,
        chat_factory=fake.factory,
        services={"mcp_tools": ()},
        skills_root=tmp_path / "skills",
        decisions=DecisionsClient(None),
    )
    state = run_all(project, runtime)
    assert state.status is Status.DONE
    assert project.story.is_file()
    reviewer = next(call for call in fake.calls if call.role == "reviewer")
    assert "rating: 18+" in reviewer.task and "genre: любовный детектив" in reviewer.task
    assert "qwen4-35b-uncensored" in fake.models
    assert "inkling-2-mini-uncensored" in fake.models
    assert "qwen4-35b-iq2" not in fake.models


def test_fairy_tale_run_stays_on_censored_models(start):
    fake = StoryFake()
    project, runtime, _ = start(fake)
    assert run_all(project, runtime).status is Status.DONE
    assert "qwen4-35b-iq2" in fake.models
    assert "qwen4-35b-uncensored" not in fake.models


def test_plan_review_fails_when_bible_is_short_of_cast_counts(start, config):
    project, runtime, _ = start(StoryFake())
    assert run_plan(project, runtime).status is Status.PLANNED
    (project.characters_dir / "marfa.md").unlink()
    bible.write_visual_lock(project)
    problems = plan_problems(project)
    assert any("main cards" in problem for problem in problems)


def test_cast_resume_adds_only_missing_cards(start):
    project, runtime, _ = start(StoryFake())
    bible.write_brief(project, bible.parse_brief(BRIEF))
    project.characters_dir.mkdir(parents=True, exist_ok=True)
    marker = character_card("alisa") + "KEEP\n"
    (project.characters_dir / "alisa.md").write_text(marker, encoding="utf-8")
    fake = StoryFake()
    runtime = Runtime(config=runtime.config, chat_factory=fake.factory, decisions=runtime.decisions, services={"mcp_tools": ()})
    assert run_plan(project, runtime).status is Status.PLANNED
    cast = next(call for call in fake.calls if call.role == "cast")
    assert "existing cards stay" in cast.task
    assert (project.characters_dir / "marfa.md").is_file()
