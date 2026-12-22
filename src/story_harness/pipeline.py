from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from enum import Enum
from functools import cache
from importlib import resources
from itertools import count
from pathlib import Path
from typing import Any

from story_harness import bible
from story_harness.config import StoryConfig, project_root
from story_harness.decisions import DecisionsClient, decisions_client
from story_harness.domain import Billing, CriticReport, ReviewVerdict, Severity, Stage, StoryProject, Verdict, needs_uncensored
from story_harness.images import PROMPTS_FILE, generate_images, images_complete
from story_harness.llm import make_chat
from story_harness.loop import RunContext, RunResult, StopReason, run_agent_loop
from story_harness.names import ensure_seed
from story_harness.textutil import word_count, wpm_for_age
from story_harness.tools import normalize_rel, write_allowed

OnEvent = Callable[[dict[str, Any]], None]
AskUser = Callable[[str], str]

CHARACTER_FILES = "bible/characters/*.md"
PLACE_FILES = "bible/places/*.md"
CHAPTER_FILES = "chapters/chapter-*.md"
PLAN_FIX_SCOPE = ("plot.md", "locations.md", CHARACTER_FILES, PLACE_FILES)
DRAFT_FIX_SCOPE = ("draft.md", CHAPTER_FILES)
CHAPTER_REF = re.compile(r"chapter-(\d+)", re.IGNORECASE)


class PipelineStage(str, Enum):
    INTERVIEW = "interview"
    CAST = "cast"
    LOCATOR = "locator"
    PLANNER = "planner"
    PLAN_CRITIC = "plan_critic"
    PLAN_FIXER = "plan_fixer"
    PLAN_REVIEW = "plan_review"
    WRITER = "writer"
    DRAFT_CRITIC = "draft_critic"
    DRAFT_FIXER = "draft_fixer"
    DRAFT_REVIEW = "draft_review"
    STORY = "story"
    ILLUSTRATOR = "illustrator"
    IMAGES = "images"


class Status(str, Enum):
    PLANNED = "planned"
    DONE = "done"
    PLAN_FAILED = "plan_failed"
    DRAFT_FAILED = "draft_failed"
    BLOCKED = "blocked"
    ERROR = "error"


class StageError(RuntimeError):
    pass


class WriterBlocked(StageError):
    pass


@dataclass
class Runtime:
    config: StoryConfig
    ask_user: AskUser | None = None
    on_event: OnEvent | None = None
    chat_factory: Callable[..., Any] = make_chat
    services: dict[str, Any] = field(default_factory=dict)
    skills_root: Path | None = None
    decisions: DecisionsClient | None = None
    ask_missing_only: bool = False


@dataclass(frozen=True)
class PipelineState:
    project: StoryProject
    status: Status | None
    stage: PipelineStage | None
    plan_reviews: int
    draft_reviews: int
    reasons: tuple[str, ...] = ()


@cache
def role_prompt(role: str) -> str:
    path = resources.files("story_harness") / "prompts" / f"{role}.md"
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def chapter_rel(number: int) -> str:
    return f"chapters/chapter-{number:02d}.md"


def _verdict_from(data: Any, stage: Stage) -> ReviewVerdict | None:
    if not isinstance(data, dict) or data.get("verdict") not in {v.value for v in Verdict}:
        return None
    return ReviewVerdict(stage, Verdict(data["verdict"]), tuple(data.get("reasons") or ()), data.get("score"))


def _verdict_data(verdict: ReviewVerdict | None) -> dict[str, Any] | None:
    if verdict is None:
        return None
    return {"verdict": verdict.verdict.value, "score": verdict.score, "reasons": list(verdict.reasons)}


def open_project(config: StoryConfig, slug: str) -> StoryProject:
    project = StoryProject.under(config.runtime.stories_dir, slug)
    meta = bible.read_meta(project)
    plan = _verdict_from(meta.get("plan_verdict"), Stage.PLAN)
    draft = _verdict_from(meta.get("draft_verdict"), Stage.DRAFT) if plan and plan.passed else None
    return replace(project, plan_verdict=plan, draft_verdict=draft, faker_seed=meta.get("faker_seed"))


def create_project(config: StoryConfig, prompt: str) -> StoryProject:
    try:
        base = bible.slug_id(prompt)[:48].strip("-")
    except ValueError:
        base = "story"
    for n in count(1):
        project = StoryProject.under(config.runtime.stories_dir, base if n == 1 else f"{base}-{n}")
        if bible.read_meta(project).get("prompt") in (None, prompt):
            break
    project.root.mkdir(parents=True, exist_ok=True)
    ensure_seed(project)
    bible.update_meta(project, prompt=prompt)
    return open_project(config, project.slug)


@dataclass(frozen=True)
class Gate:
    name: str
    stage: Stage
    critic: PipelineStage
    redo: PipelineStage
    scope: tuple[str, ...]

    def rounds(self, config: StoryConfig) -> int:
        return config.pipeline.plan_rounds if self.stage is Stage.PLAN else config.pipeline.draft_rounds


PLAN_GATE = Gate("plan", Stage.PLAN, PipelineStage.PLAN_CRITIC, PipelineStage.PLANNER, PLAN_FIX_SCOPE)
DRAFT_GATE = Gate("draft", Stage.DRAFT, PipelineStage.DRAFT_CRITIC, PipelineStage.WRITER, DRAFT_FIX_SCOPE)
GATES = {Stage.PLAN: PLAN_GATE, Stage.DRAFT: DRAFT_GATE}


class _Run:
    def __init__(self, project: StoryProject, runtime: Runtime) -> None:
        self.runtime = runtime
        self.config = runtime.config
        self.project = open_project(self.config, project.slug) if project.meta.is_file() else project
        self.decisions = runtime.decisions or decisions_client(self.config)
        self.run_id = uuid.uuid4().hex[:12]
        self.stage: PipelineStage | None = None
        self.attempted: set[PipelineStage] = set()
        self.state: dict[str, Any] = dict(bible.read_meta(self.project).get("pipeline") or {})

    def emit(self, event: str, **data: Any) -> None:
        if self.runtime.on_event:
            self.runtime.on_event({"event": event, "slug": self.project.slug, **data})

    def get(self, key: str, default: Any = None) -> Any:
        return self.state.get(key, default)

    def put(self, **fields: Any) -> None:
        self.state.update(fields)
        bible.update_meta(self.project, pipeline=self.state)

    def verdict(self, gate: Gate) -> ReviewVerdict | None:
        return self.project.plan_verdict if gate.stage is Stage.PLAN else self.project.draft_verdict

    def set_verdict(self, gate: Gate, verdict: ReviewVerdict | None) -> None:
        if verdict is not None:
            self.project = self.project.with_verdict(verdict)
        elif gate.stage is Stage.PLAN:
            self.project = replace(self.project, plan_verdict=None, draft_verdict=None)
        else:
            self.project = replace(self.project, draft_verdict=None)
        bible.update_meta(
            self.project,
            plan_verdict=_verdict_data(self.project.plan_verdict),
            draft_verdict=_verdict_data(self.project.draft_verdict),
        )

    def rel(self, path: Path) -> str:
        return path.relative_to(self.project.root).as_posix()

    def agent(self, role: str, task: str, *, deliverable: str | None = None, allowed: tuple[str, ...] = ()) -> RunResult:
        if role not in self.config.roles:
            raise StageError(f"role {role!r} is not configured")
        stage = self.stage.value if self.stage else None
        ctx = RunContext(
            config=self.config,
            project=self.project,
            system_prompt=role_prompt(role),
            deliverable=deliverable,
            allowed_writes=allowed,
            ask_user=self.runtime.ask_user if role == "interviewer" else None,
            skills_root=self.runtime.skills_root or project_root() / "skills",
            services=self.runtime.services,
            run_id=f"{self.run_id}-{stage}",
            chat_factory=self.runtime.chat_factory,
            on_event=(lambda e: self.runtime.on_event({**e, "stage": stage, "slug": self.project.slug})) if self.runtime.on_event else None,
            uncensored=_uncensored(self),
        )
        result = run_agent_loop(role, task, ctx)
        if result.stop_reason is StopReason.ERROR:
            raise StageError(f"{role} failed: {result.error}")
        if deliverable and not result.delivered:
            raise StageError(f"{role} did not write {deliverable}")
        return result

    def hint(self, question: str, context: str, options: tuple[str, ...]):
        found = self.decisions.gate(question, context, list(options))
        if found:
            self.emit("gate_hint", stage=self.stage.value if self.stage else None, choice=found.choice, confidence=found.confidence, reason=found.reason)
        return found

    def reviews(self, gate: Gate) -> int:
        return int(self.get(f"{gate.name}_reviews", 0))

    def failed(self, gate: Gate) -> bool:
        verdict = self.verdict(gate)
        return verdict is not None and not verdict.passed

    def settle(self, gate: Gate) -> Status | None:
        if not self.failed(gate):
            return None
        if self.reviews(gate) >= gate.rounds(self.config):
            return Status.PLAN_FAILED if gate.stage is Stage.PLAN else Status.DRAFT_FAILED
        reasons = list(self.verdict(gate).reasons)
        redo: dict[str, Any] = {"plan_revise": True} if gate.stage is Stage.PLAN else {"draft_revise": _chapters_to_revise(self, reasons)}
        report = self.project.critic_report(gate.stage)
        if report.is_file():
            report.replace(report.with_name(f"{gate.name}.round-{self.reviews(gate)}.md"))
        self.put(**{f"{gate.name}_fixed": False, f"{gate.name}_feedback": reasons}, **redo)
        self.set_verdict(gate, None)
        self.emit("loop_back", gate=gate.name, to=gate.redo.value, round=self.reviews(gate) + 1, reasons=reasons)
        return None


def _bullets(lines: Any) -> str:
    return "\n".join(f"- {line}" for line in lines)


def _brief_language(run: _Run) -> str:
    try:
        return bible.read_brief(run.project).language
    except (OSError, ValueError):
        return "ru"


def _seed_prompt(run: _Run) -> str:
    return str(bible.read_meta(run.project).get("prompt") or "").strip()


def _read_brief(run: _Run):
    try:
        return bible.read_brief(run.project)
    except (OSError, ValueError):
        return None


def _uncensored(run: _Run) -> bool:
    brief = _read_brief(run)
    request = _seed_prompt(run)
    if needs_uncensored(brief=brief, request=request):
        return True
    key = brief.digest() if brief else request
    if run.get("uncensored_key") == key:
        return bool(run.get("uncensored"))
    context = f"Request:\n{request}\n\n{brief.digest() if brief else 'brief.md is not written yet'}"
    hint = run.hint("Does this story need uncensored models because of 18+ rating or explicit adult content?", context, ("no", "yes"))
    value = bool(hint and hint.choice == "yes")
    run.put(uncensored=value, uncensored_key=key)
    return value


def _brief_ready(run: _Run) -> bool:
    brief = _read_brief(run)
    return brief is not None and not brief.missing_fields()


def _brief_digest(run: _Run) -> str:
    brief = _read_brief(run)
    return f"Brief: {brief.digest()}\n" if brief else ""


def _cast_counts(project: StoryProject) -> tuple[int, int]:
    cards = bible.read_characters(project)
    mains = sum(1 for card in cards if card.billing is Billing.MAIN)
    supporting = sum(1 for card in cards if card.billing is Billing.SUPPORTING)
    return mains, supporting


def _cast_complete(run: _Run) -> bool:
    if not run.project.visual_lock.is_file():
        return False
    try:
        cards = bible.read_characters(run.project)
    except ValueError:
        return False
    if not cards:
        return False
    brief = _read_brief(run)
    if brief is None or brief.cast_mains is None or brief.cast_supporting is None:
        return True
    mains, supporting = _cast_counts(run.project)
    return mains == brief.cast_mains and supporting == brief.cast_supporting


def _cast_problems(project: StoryProject) -> list[str]:
    problems = []
    try:
        cards = bible.read_characters(project)
    except ValueError as exc:
        return [f"bible/characters: {exc}"]
    if not cards:
        return ["bible/characters: no character cards"]
    try:
        brief = bible.read_brief(project)
    except (OSError, ValueError):
        return problems
    mains = [card for card in cards if card.billing is Billing.MAIN]
    supporting = [card for card in cards if card.billing is Billing.SUPPORTING]
    if brief.cast_mains is not None and len(mains) != brief.cast_mains:
        problems.append(f"bible/characters: {len(mains)} main cards, brief asks for {brief.cast_mains}")
    if brief.cast_supporting is not None and len(supporting) != brief.cast_supporting:
        problems.append(f"bible/characters: {len(supporting)} supporting cards, brief asks for {brief.cast_supporting}")
    names = [card.name for card in cards]
    if len(names) != len(set(names)):
        problems.append("bible/characters: duplicate character names")
    return problems


def _derive_plan(run: _Run) -> None:
    errors = []
    try:
        bible.write_locations(run.project)
        bible.sync_place_beats(run.project)
    except (OSError, ValueError) as exc:
        errors.append(f"plot.md: {exc}")
    run.put(plan_errors=errors)


def plan_problems(project: StoryProject) -> list[str]:
    problems = _cast_problems(project)
    if not project.visual_lock.is_file():
        problems.append("bible/visual-lock.md is missing")
    try:
        plan = bible.read_plot(project)
        unknown = plan.unknown_places(bible.read_places(project))
        if unknown:
            problems.append(f"plot.md: beats use place ids with no card: {', '.join(unknown)}")
        plot_text = project.plot.read_text(encoding="utf-8")
        for card in bible.read_characters(project):
            if card.billing is Billing.MAIN and card.name not in plot_text:
                problems.append(f"plot.md: main character {card.name} has no beat")
    except (OSError, ValueError) as exc:
        problems.append(f"plot.md: {exc}")
    return problems


def draft_problems(project: StoryProject) -> list[str]:
    if not project.draft.is_file():
        return ["draft.md is missing"]
    lines = project.draft.read_text(encoding="utf-8").strip().splitlines()
    problems = [] if lines and lines[0].startswith("# ") else ["draft.md: first line must be '# Title'"]
    chapters = sum(1 for line in lines if line.startswith("## "))
    expected = len(bible.read_plot(project).chapters)
    if chapters != expected:
        problems.append(f"draft.md: {chapters} chapters, plot.md has {expected}")
    problems.extend(_length_problems(project))
    return problems


def _draft_budget(project: StoryProject) -> str:
    try:
        brief = bible.read_brief(project)
    except (OSError, ValueError):
        return ""
    if not brief.reading_minutes or not brief.age or not project.draft.is_file():
        return ""
    target = brief.reading_minutes * wpm_for_age(brief.age)
    count = word_count(project.draft.read_text(encoding="utf-8"))
    low, high = round(target * 0.8), round(target * 1.2)
    return (
        f"draft.md is {count} words. The brief asks for about {round(target)} words, allowed {low}-{high}. "
        "Cut repetition with edit_file until check_diff shows the draft inside that range. Do not paste the draft."
    )


def _chapter_budget(project: StoryProject, chapters: int) -> str:
    try:
        brief = bible.read_brief(project)
    except (OSError, ValueError):
        return ""
    if not brief.reading_minutes or not brief.age or chapters < 1:
        return ""
    target = brief.reading_minutes * wpm_for_age(brief.age)
    share = max(1, round(target / chapters))
    low, high = round(target * 0.8), round(target * 1.2)
    return (
        f"Word budget: the whole tale is about {round(target)} words, allowed {low}-{high}. "
        f"This chapter should stay near {share} words."
    )


def _length_problems(project: StoryProject) -> list[str]:
    try:
        brief = bible.read_brief(project)
    except (OSError, ValueError):
        return []
    if not brief.reading_minutes or not brief.age:
        return []
    target = brief.reading_minutes * wpm_for_age(brief.age)
    count = word_count(project.draft.read_text(encoding="utf-8"))
    low, high = round(target * 0.8), round(target * 1.2)
    if low <= count <= high:
        return []
    return [f"draft.md: {count} words, brief asks for {brief.reading_minutes} min, about {round(target)} words (allowed {low}-{high})"]


def _chapter_block(text: str, heading: str) -> str:
    lines = [line for line in text.strip().splitlines() if not line.startswith("# ")]
    while lines and not lines[0].strip():
        lines.pop(0)
    if lines and lines[0].startswith("## "):
        lines.pop(0)
    return f"{heading}\n\n" + "\n".join(lines).strip()


def assemble_draft(project: StoryProject) -> bool:
    plan = bible.read_plot(project)
    word = bible.chapter_word(bible.read_brief(project).language if project.brief.is_file() else "ru")
    blocks = []
    for number, chapter in enumerate(plan.chapters, 1):
        heading = f"## {word} {number}. {chapter.title}".rstrip(". ")
        blocks.append(_chapter_block((project.root / chapter_rel(number)).read_text(encoding="utf-8"), heading))
    return bible.write_text(project.draft, f"# {plan.title}\n\n" + "\n\n".join(blocks) + "\n")


def split_draft(project: StoryProject) -> bool:
    sections = re.split(r"^(?=## )", project.draft.read_text(encoding="utf-8"), flags=re.MULTILINE)[1:]
    if len(sections) != len(bible.read_plot(project).chapters):
        return False
    for number, section in enumerate(sections, 1):
        bible.write_text(project.root / chapter_rel(number), section.strip() + "\n")
    return True


def _replan(run: _Run, gate: Gate, report: CriticReport) -> None:
    reasons = [issue.note for issue in report.issues if issue.severity is Severity.REPLAN]
    rounds = int(run.get("replans", 0)) + 1
    if rounds > run.config.pipeline.plan_rounds:
        run.put(replans=rounds, replan_failed=reasons)
        return
    for stage in (Stage.PLAN, Stage.DRAFT):
        path = run.project.critic_report(stage)
        if path.is_file():
            path.replace(path.with_name(f"{stage.value}.replan-{rounds}.md"))
    chapters = []
    if run.project.plot.is_file():
        chapters = list(range(1, len(bible.read_plot(run.project).chapters) + 1))
    run.put(
        replans=rounds,
        plan_revise=True,
        plan_fixed=False,
        plan_feedback=reasons,
        draft_revise=chapters,
        draft_fixed=False,
    )
    run.set_verdict(PLAN_GATE, None)
    run.emit("loop_back", gate=gate.name, to=PipelineStage.PLANNER.value, round=rounds, reasons=reasons)


def _chapters_to_revise(run: _Run, reasons: list[str]) -> list[int]:
    total = len(bible.read_plot(run.project).chapters)
    report = run.project.critic_report(Stage.DRAFT)
    text = "\n".join([*reasons, report.read_text(encoding="utf-8") if report.is_file() else ""])
    word = bible.chapter_word(_brief_language(run))
    short = re.escape(word[:2])
    found = {int(n) for n in CHAPTER_REF.findall(text)}
    found |= {int(n) for n in re.findall(rf"(?:{re.escape(word)}\w*|{short}\w*)\.?\s*(\d+)", text, re.IGNORECASE)}
    picked = sorted(n for n in found if 1 <= n <= total)
    return picked or list(range(1, total + 1))


def _missing_chapters(run: _Run) -> list[int]:
    total = len(bible.read_plot(run.project).chapters)
    return [n for n in range(1, total + 1) if not (run.project.root / chapter_rel(n)).is_file()]


def _fix_targets(run: _Run, report: CriticReport, gate: Gate) -> tuple[str, ...]:
    targets = (normalize_rel(issue.target) for issue in report.issues)
    return tuple(dict.fromkeys(t for t in targets if write_allowed(t, gate.scope) and (run.project.root / t).is_file()))


def _interview(run: _Run) -> dict[str, Any] | None:
    request = _seed_prompt(run) or "(no request given)"
    if not run.runtime.ask_user:
        mode = (
            "Non-interactive run: ask_user is not available. Take every field the request already states. "
            "Do not invent defaults. If a required field is still missing, do not write brief.md."
        )
    elif run.runtime.ask_missing_only:
        mode = (
            "Auto run: take every answer the request already gives. Call ask_user only for a required brief field "
            "the request leaves open, one question per field."
        )
    else:
        mode = "Interview the reader with ask_user, one question at a time. Ask only for fields the request leaves open."
    task = f"Reader request:\n{request}\n\n{mode}\nWrite brief.md."
    for attempt in range(2):
        run.agent("interviewer", task, deliverable="brief.md")
        try:
            brief = bible.read_brief(run.project)
        except (OSError, ValueError) as exc:
            raise StageError(f"brief.md: {exc}") from None
        missing = brief.missing_fields()
        if missing:
            raise StageError(f"brief.md is missing: {', '.join(missing)}")
        verdict = _judge_brief(run, request, brief)
        if verdict is None:
            return None
        if attempt == 0:
            run.project.brief.unlink(missing_ok=True)
            task = (
                f"Reader request:\n{request}\n\n{mode}\n"
                f"The previous brief.md was rejected: {verdict}\n"
                "Rewrite brief.md from the request. Do not invent fields the reader did not give.\nWrite brief.md."
            )
            continue
        raise StageError(f"brief.md rejected: {verdict}")
    return None


def _judge_brief(run: _Run, request: str, brief) -> str | None:
    context = f"Reader request:\n{request}\n\n{brief.digest()}\n\n{run.project.brief.read_text(encoding='utf-8')}"
    hint = run.hint(
        "Does brief.md match the reader request? Fail if it invents age, genre, rating, ending or content the reader did not ask for, or if erotica is requested for a minor.",
        context,
        ("pass", "fail"),
    )
    if hint and hint.choice == "fail":
        return hint.reason or "brief does not match the reader request"
    return None


def _write_lock(run: _Run) -> None:
    bible.write_visual_lock(run.project, style=bible.style_for_brief(_read_brief(run)))


def _cast(run: _Run) -> dict[str, Any] | None:
    brief = _read_brief(run)
    task = "Read brief.md and write character cards under bible/characters/. Write mains first, then secondaries in batches of 5-8."
    if brief:
        task += f" Need {brief.cast_mains} mains and {brief.cast_supporting} supporting cards."
    try:
        if bible.read_characters(run.project):
            task += "\nThe existing cards stay; add only missing characters."
    except ValueError as exc:
        task += f"\nThe existing cards are invalid and must be rewritten: {exc}"
    run.agent("cast", task, allowed=(CHARACTER_FILES,))
    try:
        cards = bible.read_characters(run.project)
    except ValueError as exc:
        raise StageError(f"cast wrote an invalid card: {exc}") from None
    if not cards:
        raise StageError("cast wrote no character cards")
    _write_lock(run)
    problems = _cast_problems(run.project)
    if problems:
        raise StageError("; ".join(problems))
    return {"characters": [card.id for card in cards]}


def _locator(run: _Run) -> dict[str, Any] | None:
    run.agent("locator", "Read brief.md and bible/characters/, then write one card per place under bible/places/.", allowed=(PLACE_FILES,))
    try:
        places = bible.read_places(run.project)
    except ValueError as exc:
        raise StageError(f"locator wrote an invalid card: {exc}") from None
    if not places:
        raise StageError("locator wrote no place cards")
    run.put(locator_done=True)
    return {"places": [place.id for place in places]}


def _planner(run: _Run) -> dict[str, Any] | None:
    task = "Plan the tale from brief.md and the bible. Write plot.md."
    if run.get("plan_revise"):
        rounds = run.reviews(PLAN_GATE)
        task += (
            f"\n\nRevision round {rounds + 1}. The plan failed review. Rewrite plot.md so these reasons no longer apply:\n"
            f"{_bullets(run.get('plan_feedback') or [])}\nThe previous critic report is critic/plan.round-{rounds}.md."
        )
    run.agent("planner", task, deliverable="plot.md")
    _derive_plan(run)
    run.put(plan_revise=False)
    return {"errors": run.get("plan_errors")} if run.get("plan_errors") else None


def _critic(gate: Gate) -> Callable[[_Run], dict[str, Any] | None]:
    def critic(run: _Run) -> dict[str, Any] | None:
        report = run.rel(run.project.critic_report(gate.stage))
        if gate.stage is Stage.PLAN:
            task = f"{_brief_digest(run)}Attack the plan: brief.md, plot.md, locations.md, bible/."
            checks = plan_problems(run.project)
        else:
            task = f"{_brief_digest(run)}Question the draft: brief.md, plot.md, bible/, draft.md (assembled from chapters/)."
            checks = draft_problems(run.project)
        if checks:
            task += f"\nHarness checks already found:\n{_bullets(checks)}"
        result = run.agent("critic", f"{task}\nWrite {report}.", deliverable=report)
        parsed = bible.parse_critic(run.project.critic_report(gate.stage).read_text(encoding="utf-8"), gate.stage)
        if any(issue.severity is Severity.REPLAN for issue in parsed.issues):
            _replan(run, gate, parsed)
        return {"issues": len(parsed.issues), "blocking": parsed.blocking, "files": result.files_written}

    return critic


def _fixer(gate: Gate) -> Callable[[_Run], dict[str, Any] | None]:
    def fixer(run: _Run) -> dict[str, Any] | None:
        path = run.project.critic_report(gate.stage)
        text = path.read_text(encoding="utf-8")
        report = bible.parse_critic(text, gate.stage)
        if any(issue.severity is Severity.REPLAN for issue in report.issues):
            run.put(**{f"{gate.name}_fixed": True})
            return {"skipped": "critic sent the plot back to planning"}
        targets = _fix_targets(run, report, gate)
        skipped = None
        if not targets:
            skipped = "no fixable targets in the critic report"
        elif not report.blocking:
            hint = run.hint("Do these minor critic issues need a fixer pass before review?", text, ("fix", "skip"))
            if hint and hint.choice == "skip":
                skipped = f"decisions gate: {hint.reason or 'minor issues only'}"
        if skipped:
            run.put(**{f"{gate.name}_fixed": True})
            return {"skipped": skipped}
        task = f"Critic report: {run.rel(path)}. Fix its issues in these files only: {', '.join(targets)}.\n\n{text}"
        if gate.stage is Stage.DRAFT:
            task += f"\n\n{_draft_budget(run.project)}"
        result = run.agent("fixer", task, allowed=targets)
        written = result.files_written
        if report.blocking and not written:
            raise StageError("fixer did not edit any file")
        if gate.stage is Stage.PLAN:
            if any(write_allowed(f, ("plot.md", PLACE_FILES)) for f in written):
                _derive_plan(run)
            if any(write_allowed(f, (CHARACTER_FILES,)) for f in written):
                _write_lock(run)
        elif written:
            if "draft.md" not in written or split_draft(run.project):
                assemble_draft(run.project)
        run.put(**{f"{gate.name}_fixed": True})
        return {"targets": list(targets), "files": written}

    return fixer


def _review(gate: Gate) -> Callable[[_Run], dict[str, Any] | None]:
    def review(run: _Run) -> dict[str, Any] | None:
        problems = plan_problems(run.project) if gate.stage is Stage.PLAN else draft_problems(run.project)
        if problems:
            verdict = ReviewVerdict(gate.stage, Verdict.FAIL, tuple(problems))
        else:
            critic_path = run.project.critic_report(gate.stage)
            critic_text = critic_path.read_text(encoding="utf-8") if critic_path.is_file() else ""
            hint = run.hint(
                f"Can the {gate.name} pass review against the brief? Fail if the files break genre, rating, ending, cast counts or requested content.",
                f"{_brief_digest(run)}\n{critic_text}",
                ("pass", "fail"),
            )
            if hint and hint.choice == "fail" and hint.confidence >= 0.75:
                verdict = ReviewVerdict(gate.stage, Verdict.FAIL, (hint.reason or f"{gate.name} failed the decisions gate",), hint.confidence * 10)
            else:
                task = (
                    f"{_brief_digest(run)}{gate.name.capitalize()} gate. "
                    "Judge the files against the story-review checks and reply with the JSON verdict only."
                )
                verdict = bible.parse_verdict(run.agent("reviewer", task).text, gate.stage)
        run.put(**{f"{gate.name}_reviews": run.reviews(gate) + 1})
        run.set_verdict(gate, verdict)
        run.emit(
            "verdict",
            stage=run.stage.value,
            gate=gate.name,
            verdict=verdict.verdict.value,
            score=verdict.score,
            reasons=list(verdict.reasons),
            round=run.reviews(gate),
            max_rounds=gate.rounds(run.config),
        )
        return {"verdict": verdict.verdict.value}

    return review


def _writer(run: _Run) -> dict[str, Any] | None:
    if not run.project.can_write():
        raise WriterBlocked("writer is blocked until the plan passes review")
    plan = bible.read_plot(run.project)
    revise = list(run.get("draft_revise") or [])
    pending = revise or _missing_chapters(run)
    if not pending:
        assemble_draft(run.project)
        return {"assembled": "draft.md"}
    number = pending[0]
    chapter = plan.chapters[number - 1]
    target = chapter_rel(number)
    beats = "\n".join(f"- {b.id} | {b.place_id} | {b.summary}" for b in chapter.beats)
    task = f"Write chapter {number} of {len(plan.chapters)}, \"{chapter.title}\", to {target}.\nBeats:\n{beats}"
    task += f"\n{_chapter_budget(run.project, len(plan.chapters))}"
    if number > 1:
        earlier = ", ".join(chapter_rel(n) for n in range(1, number))
        task += f"\nEarlier chapters: {earlier}. Call story_rag and check memory first for how they end and what was promised."
    if revise:
        task += f"\n\nRevision: the draft failed review. Rewrite this chapter so these reasons no longer apply:\n{_bullets(run.get('draft_feedback') or [])}"
    run.agent("writer", task, deliverable=target)
    if revise:
        run.put(draft_revise=revise[1:])
    if not (run.get("draft_revise") or _missing_chapters(run)):
        assemble_draft(run.project)
    return {"chapter": number, "revision": bool(revise)}


def _story(run: _Run) -> dict[str, Any] | None:
    verdict = run.project.draft_verdict
    if verdict is None or not verdict.passed:
        raise StageError("story.md needs a passed draft verdict")
    bible.write_text(run.project.story, run.project.draft.read_text(encoding="utf-8"))
    return {"files": ["story.md"]}


def _illustrator(run: _Run) -> dict[str, Any] | None:
    run.agent("illustrator", f"Write image prompts for story.md into {PROMPTS_FILE}.", deliverable=PROMPTS_FILE)
    return {"files": [PROMPTS_FILE]}


def _images(run: _Run) -> dict[str, Any] | None:
    run.attempted.add(PipelineStage.IMAGES)
    try:
        return generate_images(
            run.project,
            run.config,
            client=run.runtime.services.get("image_client"),
            chat_factory=run.runtime.chat_factory,
            vision=run.runtime.services.get("vision_chat"),
            emit=lambda event, **data: run.emit(event, stage=PipelineStage.IMAGES.value, role=None, **data),
        )
    except Exception as exc:  # noqa: BLE001
        raise StageError(f"images: {exc}") from None


def _illustration_skip(run: _Run) -> str | None:
    if not run.config.images_enabled:
        return "images are disabled or no image model is set"
    if not run.project.can_illustrate():
        return "needs bible/visual-lock.md and a passed draft"
    return None


def _no_skip(run: _Run) -> str | None:
    return None


def _fixed(gate: Gate) -> Callable[[_Run], bool]:
    return lambda run: bool(run.get(f"{gate.name}_fixed"))


def _reviewed(gate: Gate) -> Callable[[_Run], bool]:
    return lambda run: run.verdict(gate) is not None


def _writer_done(run: _Run) -> bool:
    return run.project.draft.is_file() and not run.get("draft_revise") and not _missing_chapters(run)


@dataclass(frozen=True)
class StageSpec:
    stage: PipelineStage
    role: str | None
    phase: Stage
    done: Callable[[_Run], bool]
    run: Callable[[_Run], dict[str, Any] | None]
    skip: Callable[[_Run], str | None] = _no_skip


STAGES: tuple[StageSpec, ...] = (
    StageSpec(PipelineStage.INTERVIEW, "interviewer", Stage.PLAN, _brief_ready, _interview),
    StageSpec(
        PipelineStage.CAST,
        "cast",
        Stage.PLAN,
        _cast_complete,
        _cast,
    ),
    StageSpec(
        PipelineStage.LOCATOR,
        "locator",
        Stage.PLAN,
        lambda r: bool(r.get("locator_done")) or (r.project.plot.is_file() and any(r.project.places_dir.glob("*.md"))),
        _locator,
    ),
    StageSpec(PipelineStage.PLANNER, "planner", Stage.PLAN, lambda r: r.project.plot.is_file() and not r.get("plan_revise"), _planner),
    StageSpec(PipelineStage.PLAN_CRITIC, "critic", Stage.PLAN, lambda r: r.project.critic_report(Stage.PLAN).is_file(), _critic(PLAN_GATE)),
    StageSpec(PipelineStage.PLAN_FIXER, "fixer", Stage.PLAN, _fixed(PLAN_GATE), _fixer(PLAN_GATE)),
    StageSpec(PipelineStage.PLAN_REVIEW, "reviewer", Stage.PLAN, _reviewed(PLAN_GATE), _review(PLAN_GATE)),
    StageSpec(PipelineStage.WRITER, "writer", Stage.DRAFT, _writer_done, _writer),
    StageSpec(PipelineStage.DRAFT_CRITIC, "critic", Stage.DRAFT, lambda r: r.project.critic_report(Stage.DRAFT).is_file(), _critic(DRAFT_GATE)),
    StageSpec(PipelineStage.DRAFT_FIXER, "fixer", Stage.DRAFT, _fixed(DRAFT_GATE), _fixer(DRAFT_GATE)),
    StageSpec(PipelineStage.DRAFT_REVIEW, "reviewer", Stage.DRAFT, _reviewed(DRAFT_GATE), _review(DRAFT_GATE)),
    StageSpec(PipelineStage.STORY, None, Stage.DRAFT, lambda r: r.project.story.is_file(), _story),
    StageSpec(PipelineStage.ILLUSTRATOR, "illustrator", Stage.DRAFT, lambda r: (r.project.root / PROMPTS_FILE).is_file(), _illustrator, _illustration_skip),
    StageSpec(
        PipelineStage.IMAGES,
        None,
        Stage.DRAFT,
        lambda r: PipelineStage.IMAGES in r.attempted or images_complete(r.project),
        _images,
        _illustration_skip,
    ),
)


def _next(run: _Run, phases: tuple[Stage, ...], announce: set[PipelineStage] | None = None) -> StageSpec | None:
    for spec in STAGES:
        if spec.phase not in phases or spec.done(run):
            continue
        reason = spec.skip(run)
        if reason is None:
            return spec
        if announce is not None and spec.stage not in announce:
            announce.add(spec.stage)
            run.emit("stage_skip", stage=spec.stage.value, role=spec.role, reason=reason)
    return None


def _state(run: _Run, status: Status | None, stage: PipelineStage | None, reasons: tuple[str, ...] = ()) -> PipelineState:
    return PipelineState(run.project, status, stage, run.reviews(PLAN_GATE), run.reviews(DRAFT_GATE), reasons)


def _drive(project: StoryProject, runtime: Runtime, phases: tuple[Stage, ...]) -> PipelineState:
    run = _Run(project, runtime)
    run.emit("pipeline_start", phases=[phase.value for phase in phases])
    announced: set[PipelineStage] = set()
    while True:
        if run.get("replan_failed"):
            return _finish(run, Status.PLAN_FAILED, tuple(run.get("replan_failed")), PipelineStage.PLANNER)
        failed = next((status for phase in phases if (status := run.settle(GATES[phase]))), None)
        if failed:
            return _finish(run, failed, run.verdict(GATES[Stage.PLAN if failed is Status.PLAN_FAILED else Stage.DRAFT]).reasons)
        spec = _next(run, phases, announced)
        if spec is None:
            return _finish(run, Status.DONE if Stage.DRAFT in phases else Status.PLANNED)
        if spec.phase is Stage.DRAFT and not run.project.can_write():
            return _finish(run, Status.BLOCKED, ("the plan has not passed review",), spec.stage)
        run.stage = spec.stage
        run.emit("stage_start", stage=spec.stage.value, role=spec.role)
        try:
            info = spec.run(run) or {}
        except StageError as exc:
            run.emit("stage_error", stage=spec.stage.value, role=spec.role, error=str(exc))
            return _finish(run, Status.ERROR, (str(exc),), spec.stage)
        run.emit("stage_end", stage=spec.stage.value, role=spec.role, **info)


def _finish(run: _Run, status: Status, reasons: tuple[str, ...] = (), stage: PipelineStage | None = None) -> PipelineState:
    run.put(status=status.value)
    run.emit("pipeline_end", status=status.value, stage=stage.value if stage else None, reasons=list(reasons))
    return _state(run, status, stage, tuple(reasons))


def run_plan(project: StoryProject, runtime: Runtime) -> PipelineState:
    return _drive(project, runtime, (Stage.PLAN,))


def run_write(project: StoryProject, runtime: Runtime) -> PipelineState:
    return _drive(project, runtime, (Stage.DRAFT,))


def run_all(project: StoryProject, runtime: Runtime) -> PipelineState:
    return _drive(project, runtime, (Stage.PLAN, Stage.DRAFT))


def current_state(project: StoryProject, config: StoryConfig) -> PipelineState:
    run = _Run(project, Runtime(config=config, decisions=DecisionsClient(None)))
    for gate in (PLAN_GATE, DRAFT_GATE):
        if run.failed(gate):
            if run.reviews(gate) >= gate.rounds(config):
                status = Status.PLAN_FAILED if gate.stage is Stage.PLAN else Status.DRAFT_FAILED
                return _state(run, status, None, run.verdict(gate).reasons)
            return _state(run, None, gate.redo)
    spec = _next(run, (Stage.PLAN, Stage.DRAFT))
    if spec is None:
        return _state(run, Status.DONE, None)
    if spec.phase is Stage.DRAFT and not run.project.can_write():
        return _state(run, Status.BLOCKED, spec.stage)
    return _state(run, Status.PLANNED if spec.phase is Stage.DRAFT else None, spec.stage)
