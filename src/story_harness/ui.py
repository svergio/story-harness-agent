from __future__ import annotations

from collections import deque
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

from rich.console import Console, Group, RenderableType
from rich.live import Live
from rich.panel import Panel
from rich.spinner import Spinner
from rich.table import Table
from rich.text import Text

from story_harness import __version__
from story_harness.config import StoryConfig
from story_harness.pipeline import STAGES, PipelineState, Status

Event = dict[str, Any]

BANNER = r"""
     _
 ___| |_ ___  _ __ _   _
/ __| __/ _ \| '__| | | |
\__ \ || (_) | |  | |_| |
|___/\__\___/|_|   \__, |
                   |___/
"""
ROLE_COLORS = {
    "interviewer": "bright_cyan",
    "cast": "magenta",
    "locator": "green",
    "planner": "blue",
    "critic": "red",
    "fixer": "yellow",
    "reviewer": "bright_magenta",
    "writer": "bright_green",
    "illustrator": "bright_blue",
}
MARKS = {
    "pending": ("[ ]", "dim"),
    "active": ("[>]", "bold cyan"),
    "done": ("[x]", "green"),
    "skipped": ("[-]", "dim"),
    "failed": ("[!]", "bold red"),
}
STATUS_STYLES = {
    Status.DONE.value: "bold green",
    Status.PLANNED.value: "bold green",
    Status.BLOCKED.value: "bold yellow",
}
PHASES = ("plan", "draft")
STEP_LINES = 8
ROLE_WIDTH = 11
STAGE_ROLES = {spec.stage.value: spec.role for spec in STAGES}
STAGE_PHASES = {spec.stage.value: spec.phase.value for spec in STAGES}


def role_style(role: str | None) -> str:
    return f"bold {ROLE_COLORS.get(role or '', 'white')}"


def role_label(role: str | None, fallback: str = "harness") -> Text:
    return Text(f"{role or fallback:<{ROLE_WIDTH}}", style=role_style(role))


def endpoint_host(url: str | None) -> str:
    if not url:
        return "not set"
    parsed = urlparse(url)
    host = parsed.hostname or "?"
    return f"{host}:{parsed.port}" if parsed.port else host


def banner(config: StoryConfig) -> RenderableType:
    models = config.models
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="dim")
    grid.add_column()
    rows = (
        ("decision", models.decision),
        ("tools", models.tools),
        ("vision", models.vision),
        ("image", models.image if config.images_enabled else f"{models.image or 'none'} (images off)"),
        ("decisions", models.decisions or "off"),
        ("endpoint", endpoint_host(config.runtime.llm_base_url)),
    )
    for label, value in rows:
        grid.add_row(label, value)
    title = Text.assemble(("story-harness-agent", "bold"), f" {__version__}  ", ("nine agents, two phases, one fairy tale", "dim"))
    return Group(Text(BANNER.strip("\n"), style="bold cyan"), title, grid)


def status_text(status: str | None) -> Text:
    value = status or "in progress"
    return Text(value, style=STATUS_STYLES.get(value, "bold red" if status else "yellow"))


def show_state(console: Console, state: PipelineState) -> None:
    line = Text.assemble(("story ", "dim"), (state.project.slug, "bold"), "  ", status_text(state.status.value if state.status else None))
    if state.stage:
        line.append(f"  at {state.stage.value}", style="dim")
    console.print(line, soft_wrap=True)
    for reason in state.reasons:
        console.print(Text(f"  - {reason}", style="red"), soft_wrap=True)
    if state.status is Status.DONE:
        console.print(Text.assemble(("story written: ", "green"), str(state.project.story)), soft_wrap=True)
    elif state.status is Status.PLANNED:
        console.print(Text.assemble(("plan ready, continue with: ", "green"), f"story --run {state.project.slug}"), soft_wrap=True)


def _score(event: Event) -> str:
    score = event.get("score")
    return "" if score is None else f"  score {score:g}" if isinstance(score, (int, float)) else f"  score {score}"


def _extras(event: Event) -> str:
    shown = []
    for key, value in event.items():
        if key in {"event", "slug", "stage", "role"}:
            continue
        if isinstance(value, (list, tuple)):
            value = ", ".join(map(str, value)) or "-"
        shown.append(f"{key}={value}")
    return "  ".join(shown)


class Renderer:
    def __init__(self, console: Console, live: bool | None = None) -> None:
        self.console = console
        self.live_mode = console.is_terminal and not console.is_dumb_terminal if live is None else live
        self.slug = ""
        self.stages: dict[str, str] = {}
        self.active: dict[str, Spinner] = {}
        self.steps: deque[Text] = deque(maxlen=STEP_LINES)
        self._live: Live | None = None

    def __call__(self, event: Event) -> None:
        HANDLERS.get(event.get("event", ""), Renderer.on_unknown)(self, event)

    def close(self) -> None:
        if self._live:
            self._live.stop()
            self._live = None

    def ask(self, question: str, read: Callable[[], str]) -> str:
        live = self._live
        if live:
            live.stop()
        self.console.print(Panel(Text(question), title=Text("interviewer asks", style=role_style("interviewer")), border_style=ROLE_COLORS["interviewer"], expand=False))
        try:
            return read()
        finally:
            if live:
                live.start()

    def line(self, role: str | None, *parts: Any, fallback: str = "harness") -> None:
        self.console.print(Text.assemble(role_label(role, fallback), " ", *parts), soft_wrap=True, highlight=False)

    def step(self, role: str | None, *parts: Any) -> None:
        text = Text.assemble(role_label(role), " ", ("  > ", "dim"), *parts)
        if self._live:
            text.no_wrap, text.overflow = True, "ellipsis"
            self.steps.append(text)
        else:
            self.console.print(text, soft_wrap=True, highlight=False)

    def mark(self, stage: str | None, state: str) -> None:
        if stage in self.stages:
            self.stages[stage] = state

    def checklist(self) -> RenderableType:
        grid = Table.grid(padding=(0, 4))
        columns = []
        for phase in PHASES:
            lines = [Text(phase, style="bold underline")]
            for stage, state in self.stages.items():
                if STAGE_PHASES.get(stage) != phase:
                    continue
                mark, style = MARKS[state]
                role = STAGE_ROLES.get(stage)
                lines.append(Text.assemble((f"{mark} ", style), (f"{stage:<13}", style if state != "active" else "bold"), (role or "-", role_style(role) if state != "pending" else "dim")))
            if len(lines) > 1:
                columns.append(Group(*lines))
        if columns:
            grid.add_row(*columns)
        return grid

    def render(self) -> RenderableType:
        parts: list[RenderableType] = [self.checklist(), Text("")]
        parts.extend(self.active.values())
        if self.steps:
            parts.append(Panel(Group(*self.steps), title="steps", title_align="left", border_style="dim"))
        return Panel(Group(*parts), title=Text(f"story {self.slug}", style="bold"), title_align="left", border_style="cyan")

    def _activity(self, event: Event, doing: str) -> None:
        spinner = self.active.get(event.get("stage") or "")
        if spinner is None:
            return
        role = event.get("role")
        steps = f"step {event['step']}/{event['max_steps']}  " if "step" in event and "max_steps" in event else ""
        text = Text.assemble(role_label(role), " ", (f"{event.get('stage', ''):<13}", "dim"), (steps, "dim"), doing)
        text.no_wrap, text.overflow = True, "ellipsis"
        spinner.update(text=text)

    def on_pipeline_start(self, event: Event) -> None:
        self.slug = event.get("slug", "")
        phases = event.get("phases") or list(PHASES)
        self.stages = {stage: "pending" for stage, phase in STAGE_PHASES.items() if phase in phases}
        self.active.clear()
        self.steps.clear()
        self.line(None, ("start ", "bold"), (self.slug, "bold"), (f"  phases: {', '.join(phases)}", "dim"))
        if self.live_mode and self._live is None:
            self._live = Live(get_renderable=self.render, console=self.console, refresh_per_second=12, transient=True)
            self._live.start()

    def on_stage_start(self, event: Event) -> None:
        stage = event.get("stage", "")
        for earlier in self.stages:
            if earlier == stage:
                break
            if self.stages[earlier] == "pending":
                self.stages[earlier] = "done"
        self.mark(stage, "active")
        role = event.get("role")
        self.active[stage] = Spinner("dots", style=role_style(role))
        self._activity(event, "starting")
        self.line(role, (f"{stage:<13}", "bold"), ("start", "dim"))

    def on_stage_end(self, event: Event) -> None:
        stage = event.get("stage", "")
        self.mark(stage, "done")
        self.active.pop(stage, None)
        extras = _extras(event)
        self.line(event.get("role"), (f"{stage:<13}", "bold"), ("done", "green"), (f"  {extras}" if extras else "", "dim"))

    def on_stage_skip(self, event: Event) -> None:
        self.mark(event.get("stage"), "skipped")
        self.line(event.get("role"), (f"{event.get('stage', ''):<13}", "bold"), ("skipped", "dim"), (f"  {event.get('reason', '')}", "dim"))

    def on_stage_error(self, event: Event) -> None:
        stage = event.get("stage", "")
        self.mark(stage, "failed")
        self.active.pop(stage, None)
        self.line(event.get("role"), (f"{stage:<13}", "bold"), ("FAILED", "bold red"), f"  {event.get('error', '')}")

    def on_verdict(self, event: Event) -> None:
        verdict = str(event.get("verdict", "?"))
        style = "bold green" if verdict == "pass" else "bold red"
        rounds = f"  round {event.get('round', '?')}/{event.get('max_rounds', '?')}"
        self.line("reviewer", (f"{event.get('gate', '')} gate ", "bold"), (verdict.upper(), style), (_score(event), "bold"), (rounds, "dim"))
        for reason in list(event.get("reasons") or [])[:3]:
            self.console.print(Text(f"{'':<{ROLE_WIDTH}}   - {reason}", style="dim"), soft_wrap=True)

    def on_loop_back(self, event: Event) -> None:
        gate, target = event.get("gate", ""), event.get("to", "")
        if gate in PHASES:
            reset = False
            for stage in self.stages:
                reset = reset or stage == target
                if reset and STAGE_PHASES.get(stage) == gate:
                    self.stages[stage] = "pending"
        self.line(None, ("loop back ", "bold yellow"), f"{gate} -> {target}", (f"  round {event.get('round', '?')}", "dim"), fallback="harness")

    def on_gate_hint(self, event: Event) -> None:
        confidence = event.get("confidence")
        shown = f" ({confidence:.2f})" if isinstance(confidence, (int, float)) else ""
        self.line(None, ("gate hint ", "bold"), f"{event.get('choice', '?')}{shown}", (f"  {event.get('reason') or ''}", "dim"), fallback="decisions")

    def on_pipeline_end(self, event: Event) -> None:
        if self._live:
            self.close()
            self.console.print(Panel(self.checklist(), title=Text(f"story {self.slug}", style="bold"), title_align="left", border_style="cyan"))
        self.active.clear()
        status = event.get("status")
        self.line(None, ("end ", "bold"), status_text(status), (f"  at {event['stage']}" if event.get("stage") else "", "dim"))

    def on_llm(self, event: Event) -> None:
        self._activity(event, "thinking")

    def on_tool(self, event: Event) -> None:
        tool, args = event.get("tool", "?"), event.get("args", "")
        self._activity(event, f"{tool}({args})")
        self.step(event.get("role"), (tool, "bold"), (f"  {args}" if args else "", "dim"))

    def on_landing(self, event: Event) -> None:
        self._activity(event, "landing")
        self.line(event.get("role"), ("landing", "yellow"), ("  tools off, asking for the final document", "dim"))

    def on_continue(self, event: Event) -> None:
        self._activity(event, "continuing")
        self.step(event.get("role"), ("continue", "yellow"), ("  reply was cut at the length limit", "dim"))

    def on_adopt(self, event: Event) -> None:
        self.step(event.get("role"), ("saved reply", "green"), f"  as {event.get('path', '?')}")

    def on_image(self, event: Event) -> None:
        ok = event.get("ok", False)
        detail = event.get("path", "") if ok else event.get("error", "")
        extra = "  (regenerated)" if event.get("regenerated") else ""
        self.line(None, (f"{event.get('kind', 'image')} ", "bold"), (event.get("id", "?"), "bold"), ("  ok  " if ok else "  FAILED  ", "green" if ok else "bold red"), detail, (extra, "dim"), fallback="images")

    def on_vision_mismatch(self, event: Event) -> None:
        self.line(None, ("vision ", "bold yellow"), f"{event.get('id', '?')} does not match its tokens, regenerating", fallback="images")

    def on_unknown(self, event: Event) -> None:
        self.line(event.get("role"), (str(event.get("event", "event")), "bold"), (f"  {_extras(event)}", "dim"))


HANDLERS: dict[str, Callable[[Renderer, Event], None]] = {
    "pipeline_start": Renderer.on_pipeline_start,
    "stage_start": Renderer.on_stage_start,
    "stage_end": Renderer.on_stage_end,
    "stage_skip": Renderer.on_stage_skip,
    "stage_error": Renderer.on_stage_error,
    "verdict": Renderer.on_verdict,
    "loop_back": Renderer.on_loop_back,
    "gate_hint": Renderer.on_gate_hint,
    "pipeline_end": Renderer.on_pipeline_end,
    "llm": Renderer.on_llm,
    "tool": Renderer.on_tool,
    "landing": Renderer.on_landing,
    "continue": Renderer.on_continue,
    "adopt": Renderer.on_adopt,
    "image": Renderer.on_image,
    "vision_mismatch": Renderer.on_vision_mismatch,
}
