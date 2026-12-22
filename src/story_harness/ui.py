from __future__ import annotations

import os
import sys
import time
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
SPIN = "|/-\\"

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


def plain_mode(console: Console | None = None) -> bool:
    if os.environ.get("NO_COLOR"):
        return True
    if console is not None:
        return (not console.is_terminal) or console.is_dumb_terminal
    return not sys.stdout.isatty()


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


def banner(config: StoryConfig, plain: bool = False) -> RenderableType:
    if plain:
        return Text(f"story-harness-agent {__version__}")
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
    body = Group(
        Text(BANNER.strip("\n"), style="bold cyan"),
        Text.assemble(("story-harness-agent", "bold"), f" {__version__}  ", ("nine agents, two phases, one story", "dim")),
        grid,
    )
    return Panel(body, border_style="cyan", padding=(0, 1))


def status_text(status: str | None) -> Text:
    value = status or "in progress"
    return Text(value, style=STATUS_STYLES.get(value, "bold red" if status else "yellow"))


def show_state(console: Console, state: PipelineState) -> None:
    line = Text.assemble(("story ", "dim"), (state.project.slug, "bold"), "  ", status_text(state.status.value if state.status else None))
    if state.stage:
        line.append(f"  at {state.stage.value}", style="dim")
    body: list[RenderableType] = [line]
    for reason in state.reasons:
        body.append(Text(f"  - {reason}", style="red"))
    if state.status is Status.DONE:
        body.append(Text.assemble(("story written: ", "green"), str(state.project.story)))
    elif state.status is Status.PLANNED:
        body.append(Text.assemble(("plan ready, continue with: ", "green"), f"story --run {state.project.slug}"))
    if plain_mode(console):
        for item in body:
            console.print(item, soft_wrap=True)
        return
    console.print(Panel(Group(*body), border_style="cyan", padding=(0, 1)))


def _score(event: Event) -> str:
    score = event.get("score")
    return "" if score is None else f"  score {score:g}" if isinstance(score, (int, float)) else f"  score {score}"


HIDDEN_ARGS = {"content", "text", "body", "markdown", "draft", "old_text", "new_text", "thought"}


def tool_preview(tool: str, args: str) -> str:
    shown = []
    for part in str(args).split(", "):
        key = part.split("=", 1)[0]
        if key in HIDDEN_ARGS:
            continue
        shown.append(part)
    preview = ", ".join(shown)
    return f"{tool}  {preview}".rstrip() if preview else tool


def _extras(event: Event) -> str:
    shown = []
    for key, value in event.items():
        if key in {"event", "slug", "stage", "role"}:
            continue
        if isinstance(value, (list, tuple)):
            value = ", ".join(map(str, value)) or "-"
        shown.append(f"{key}={value}")
    return "  ".join(shown)


def _bar(done: int, total: int, width: int = 22) -> Text:
    filled = 0 if total <= 0 else int(width * done / total)
    return Text.assemble(("█" * filled, "cyan"), ("░" * (width - filled), "dim"), (f"  {done}/{total}", "dim"))


class Renderer:
    def __init__(self, console: Console, live: bool | None = None) -> None:
        self.console = console
        self.live_mode = (not plain_mode(console)) if live is None else live
        self.slug = ""
        self.stages: dict[str, str] = {}
        self.active: dict[str, Spinner] = {}
        self.steps: deque[Text] = deque(maxlen=STEP_LINES)
        self.history: deque[dict[str, Any]] = deque(maxlen=STEP_LINES)
        self.note = ""
        self.started = 0.0
        self.stage_started: dict[str, float] = {}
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
        if self._live:
            return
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

    def _close_step(self, now: float) -> None:
        if self.history and self.history[-1].get("running"):
            last = self.history[-1]
            last["running"] = False
            last["elapsed"] = now - last["t0"]

    def _push_step(self, role: str | None, label: str, event: Event | None = None, *, running: bool = True) -> None:
        now = time.monotonic()
        self._close_step(now)
        event = event or {}
        self.history.append({
            "role": role,
            "label": label,
            "step": event.get("step"),
            "max_steps": event.get("max_steps"),
            "t0": now,
            "running": running,
            "elapsed": None,
        })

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

    def _step_panel(self) -> RenderableType:
        frame = SPIN[int(time.monotonic() * 8) % len(SPIN)]
        rows: list[Text] = []
        now = time.monotonic()
        for row in self.history:
            step = f"step {row['step']}/{row['max_steps']}" if row.get("step") is not None and row.get("max_steps") is not None else ""
            if row.get("running"):
                line = Text.assemble((f"{frame} ", "yellow"), role_label(row.get("role")), " ", (str(row["label"]), "yellow"), (f"  {step}" if step else "", "dim"))
            else:
                elapsed = row.get("elapsed")
                line = Text.assemble(
                    ("  ", "dim"),
                    role_label(row.get("role")),
                    " ",
                    (str(row["label"]), "dim"),
                    (f"  {step}" if step else "", "dim"),
                    (f"  {float(elapsed):.1f}s" if elapsed is not None else "", "dim"),
                )
            line.no_wrap, line.overflow = True, "ellipsis"
            rows.append(line)
        if not rows:
            rows = list(self.steps)
        return Group(Text("steps", style="dim"), *rows)

    def render(self) -> RenderableType:
        done = sum(1 for state in self.stages.values() if state in {"done", "skipped"})
        elapsed = time.monotonic() - self.started if self.started else 0.0
        header = Text.assemble((f"story {self.slug}", "bold"), (f"  {elapsed:.0f}s", "dim"))
        parts: list[RenderableType] = [_bar(done, len(self.stages)), Text(""), self.checklist(), Text("")]
        parts.extend(self.active.values())
        if self.note:
            parts.append(Text(self.note, style="bold yellow"))
        if self.history or self.steps:
            parts.append(self._step_panel())
        return Panel(Group(*parts), title=header, title_align="left", border_style="cyan")

    def _activity(self, event: Event, doing: str) -> None:
        spinner = self.active.get(event.get("stage") or "")
        if spinner is None:
            return
        role = event.get("role")
        steps = f"step {event['step']}/{event['max_steps']}  " if "step" in event and "max_steps" in event else ""
        started = self.stage_started.get(event.get("stage") or "", self.started or time.monotonic())
        elapsed = f"{time.monotonic() - started:.0f}s  "
        text = Text.assemble(role_label(role), " ", (f"{event.get('stage', ''):<13}", "dim"), (elapsed, "dim"), (steps, "dim"), doing)
        text.no_wrap, text.overflow = True, "ellipsis"
        spinner.update(text=text)

    def on_pipeline_start(self, event: Event) -> None:
        self.slug = event.get("slug", "")
        phases = event.get("phases") or list(PHASES)
        self.stages = {stage: "pending" for stage, phase in STAGE_PHASES.items() if phase in phases}
        self.active.clear()
        self.steps.clear()
        self.history.clear()
        self.note = ""
        self.started = time.monotonic()
        self.stage_started.clear()
        if self.live_mode and self._live is None:
            self._live = Live(get_renderable=self.render, console=self.console, refresh_per_second=12, transient=True)
            self._live.start()
        self.line(None, ("start ", "bold"), (self.slug, "bold"), (f"  phases: {', '.join(phases)}", "dim"))

    def on_stage_start(self, event: Event) -> None:
        stage = event.get("stage", "")
        for earlier in self.stages:
            if earlier == stage:
                break
            if self.stages[earlier] == "pending":
                self.stages[earlier] = "done"
        self.mark(stage, "active")
        role = event.get("role")
        self.stage_started[stage] = time.monotonic()
        self.active[stage] = Spinner("line", style=role_style(role))
        self._activity(event, "starting")
        self.line(role, (f"{stage:<13}", "bold"), ("start", "dim"))

    def on_stage_end(self, event: Event) -> None:
        stage = event.get("stage", "")
        self.mark(stage, "done")
        self.active.pop(stage, None)
        self._close_step(time.monotonic())
        extras = _extras(event)
        if self._live:
            self._push_step(event.get("role"), f"{stage}  done" + (f"  {extras}" if extras else ""), event, running=False)
        self.line(event.get("role"), (f"{stage:<13}", "bold"), ("done", "green"), (f"  {extras}" if extras else "", "dim"))

    def on_stage_skip(self, event: Event) -> None:
        self.mark(event.get("stage"), "skipped")
        self.line(event.get("role"), (f"{event.get('stage', ''):<13}", "bold"), ("skipped", "dim"), (f"  {event.get('reason', '')}", "dim"))

    def on_stage_error(self, event: Event) -> None:
        stage = event.get("stage", "")
        self.mark(stage, "failed")
        self.active.pop(stage, None)
        self._close_step(time.monotonic())
        self.line(event.get("role"), (f"{stage:<13}", "bold"), ("FAILED", "bold red"), f"  {event.get('error', '')}")

    def on_verdict(self, event: Event) -> None:
        verdict = str(event.get("verdict", "?"))
        style = "bold green" if verdict == "pass" else "bold red"
        rounds = f"  round {event.get('round', '?')}/{event.get('max_rounds', '?')}"
        if self._live:
            self._push_step("reviewer", f"{event.get('gate', '')} gate {verdict.upper()}{_score(event)}{rounds}", event, running=False)
            for reason in list(event.get("reasons") or [])[:3]:
                self._push_step("reviewer", f"- {reason}", running=False)
        self.line("reviewer", (f"{event.get('gate', '')} gate ", "bold"), (verdict.upper(), style), (_score(event), "bold"), (rounds, "dim"))
        if not self._live:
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
        self.note = f"loop back {gate} -> {target}  round {event.get('round', '?')}"
        if self._live:
            self._push_step(None, self.note, event, running=False)
        self.line(None, ("loop back ", "bold yellow"), f"{gate} -> {target}", (f"  round {event.get('round', '?')}", "dim"), fallback="harness")

    def on_gate_hint(self, event: Event) -> None:
        confidence = event.get("confidence")
        shown = f" ({confidence:.2f})" if isinstance(confidence, (int, float)) else ""
        if self._live:
            self._push_step(None, f"gate hint {event.get('choice', '?')}{shown}  {event.get('reason') or ''}".rstrip(), event, running=False)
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
        self._push_step(event.get("role"), "thinking", event)
        if not self._live:
            self.step(event.get("role"), ("thinking", "dim"))

    def on_tool(self, event: Event) -> None:
        tool, args = event.get("tool", "?"), str(event.get("args", ""))
        summary = tool_preview(tool, args)
        detail = summary[len(tool):].strip()
        self._activity(event, f"{tool}({detail})" if detail else tool)
        self._push_step(event.get("role"), summary, event)
        self.step(event.get("role"), (tool, "bold"), (f"  {detail}" if detail else "", "dim"))

    def on_landing(self, event: Event) -> None:
        self._activity(event, "landing")
        self._push_step(event.get("role"), "landing", event)
        if not self._live:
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
        if self._live:
            status = "ok" if ok else "FAILED"
            self._push_step(None, f"{event.get('kind', 'image')} {event.get('id', '?')}  {status}  {detail}{extra}".rstrip(), event, running=False)
        self.line(None, (f"{event.get('kind', 'image')} ", "bold"), (event.get("id", "?"), "bold"), ("  ok  " if ok else "  FAILED  ", "green" if ok else "bold red"), detail, (extra, "dim"), fallback="images")

    def on_vision_mismatch(self, event: Event) -> None:
        if self._live:
            self._push_step(None, f"vision {event.get('id', '?')} does not match its tokens, regenerating", event, running=False)
        self.line(None, ("vision ", "bold yellow"), f"{event.get('id', '?')} does not match its tokens, regenerating", fallback="images")

    def on_unknown(self, event: Event) -> None:
        if self._live:
            self._push_step(event.get("role"), f"{event.get('event', 'event')}  {_extras(event)}".rstrip(), event, running=False)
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
