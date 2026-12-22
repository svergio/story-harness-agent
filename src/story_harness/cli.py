from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from rich.console import Console

from story_harness import __version__
from story_harness.config import StoryConfig, load_config
from story_harness.llm import make_chat
from story_harness.pipeline import Runtime, Status, create_project, run_all


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="story",
        description="Write a fairy tale through specialist agent loops. With no mode flag, starts interactive chat.",
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--plan", metavar="TEXT", help="interview plus plot and location plan, then stop")
    modes.add_argument("--run", metavar="SLUG", help="continue a saved plan into writing")
    modes.add_argument("--auto", metavar="TEXT", help="full pipeline, asking only for missing brief fields")
    modes.add_argument("--print", dest="print_text", metavar="TEXT", help="one-shot run without the TUI")
    parser.add_argument("--config", type=Path, metavar="PATH", help="story YAML (default: config/story.yaml, else config/story.example.yaml)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def _mode(args: argparse.Namespace) -> str:
    for name, value in (("plan", args.plan), ("run", args.run), ("auto", args.auto), ("print", args.print_text)):
        if value is not None:
            return name
    return "interactive"


def _event_printer(console: Console) -> Callable[[dict[str, Any]], None]:
    def show(event: dict[str, Any]) -> None:
        kind = event["event"]
        if kind == "stage_start":
            console.print(f"[cyan]{event['stage']}[/] {event.get('role') or 'harness'}")
        elif kind == "stage_skip":
            console.print(f"[dim]{event['stage']} skipped: {event['reason']}[/]")
        elif kind == "verdict":
            console.print(f"{event['gate']} verdict [bold]{event['verdict']}[/] (round {event['round']}/{event['max_rounds']})")
        elif kind == "stage_error":
            console.print(f"[red]{event['stage']} failed: {event['error']}[/]")

    return show


def run_print(text: str, config: StoryConfig, console: Console, chat_factory: Callable[..., Any] | None = None) -> int:
    if chat_factory is None and not config.runtime.llm_base_url:
        console.print("[red]LLM_BASE_URL is not set; point it at an OpenAI-compatible chat endpoint in .env[/]")
        return 2
    project = create_project(config, text)
    runtime = Runtime(config=config, on_event=_event_printer(console), chat_factory=chat_factory or make_chat)
    state = run_all(project, runtime)
    if state.status is Status.DONE:
        console.print(f"[green]story written:[/] {project.story}", soft_wrap=True)
        return 0
    console.print(f"[red]{state.status.value}[/]: {'; '.join(state.reasons)}", soft_wrap=True)
    return 1


def main(argv: Sequence[str] | None = None, chat_factory: Callable[..., Any] | None = None) -> int:
    args = build_parser().parse_args(argv)
    console = Console()
    config = load_config(args.config)
    if args.print_text is not None:
        return run_print(args.print_text, config, console, chat_factory)
    console.print(f"[bold cyan]story[/] mode [bold]{_mode(args)}[/]: not implemented yet")
    console.print(f"[dim]config: {config.source}[/]", soft_wrap=True)
    return 0
