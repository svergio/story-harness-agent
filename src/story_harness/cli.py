from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.text import Text

from story_harness import __version__
from story_harness.chat import ChatApp, Read, export_report, terminal_reader
from story_harness.config import StoryConfig, load_config
from story_harness.domain import StoryProject
from story_harness.export import FORMATS
from story_harness.llm import make_chat
from story_harness.pipeline import Runtime, Status, create_project, current_state, open_project, run_all, run_plan
from story_harness.ui import Renderer, banner, plain_mode, show_state

NO_ENDPOINT = "LLM_BASE_URL is not set; point it at an OpenAI-compatible chat endpoint in .env"
SUCCESS = {Status.DONE, Status.PLANNED}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="story",
        description="Write a story from an interview brief through specialist agent loops. With no mode flag, starts interactive chat.",
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--plan", metavar="TEXT", help="interview plus plot and location plan, then stop")
    modes.add_argument("--run", metavar="SLUG", help="continue a saved plan into writing")
    modes.add_argument("--auto", metavar="TEXT", help="full pipeline, asking only for missing brief fields")
    modes.add_argument("--print", dest="print_text", metavar="TEXT", help="one-shot run without the TUI; interviews when the request is incomplete")
    parser.add_argument("--export", choices=FORMATS, help="export the finished story (md or pdf) after the run")
    parser.add_argument("--config", type=Path, metavar="PATH", help="story YAML (default: config/story.yaml, else config/story.example.yaml)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def _mode(args: argparse.Namespace) -> tuple[str, str | None]:
    for name, value in (("plan", args.plan), ("run", args.run), ("auto", args.auto), ("print", args.print_text)):
        if value is not None:
            return name, value
    return "interactive", None


def _no_endpoint(config: StoryConfig, chat_factory: Callable[..., Any] | None) -> bool:
    return chat_factory is None and not config.runtime.llm_base_url


def run_mode(
    mode: str,
    value: str,
    config: StoryConfig,
    console: Console,
    chat_factory: Callable[..., Any] | None = None,
    read: Read | None = None,
    export: str | None = None,
) -> int:
    project: StoryProject | None = None
    if mode == "run":
        project = open_project(config, value)
        if not project.meta.is_file():
            console.print(Text(f"no story {value!r} under {config.runtime.stories_dir}", style="bold red"), soft_wrap=True)
            return 1
        if export and current_state(project, config).status is Status.DONE:
            return 0 if export_report(console, project, config, export) else 1
    if _no_endpoint(config, chat_factory):
        console.print(Text(NO_ENDPOINT, style="bold red"))
        return 2
    project = project or create_project(config, value)
    renderer = Renderer(console, live=False if mode == "print" else None)
    reader = read or (terminal_reader(history=False) if sys.stdin.isatty() else None)

    def ask_user(question: str) -> str:
        return renderer.ask(question, lambda: reader("answer> "))

    runtime = Runtime(
        config=config,
        ask_user=ask_user if reader else None,
        on_event=renderer,
        chat_factory=chat_factory or make_chat,
        ask_missing_only=mode == "auto",
    )
    try:
        state = (run_plan if mode == "plan" else run_all)(project, runtime)
    finally:
        renderer.close()
    show_state(console, state)
    if export and state.status is Status.DONE and not export_report(console, project, config, export):
        return 1
    return 0 if state.status in SUCCESS else 1


def main(argv: Sequence[str] | None = None, chat_factory: Callable[..., Any] | None = None, read: Read | None = None) -> int:
    args = build_parser().parse_args(argv)
    console = Console(no_color=bool(os.environ.get("NO_COLOR")))
    config = load_config(args.config)
    mode, value = _mode(args)
    if mode == "interactive":
        return ChatApp(config, console, chat_factory, read).loop()
    if mode != "print":
        console.print(banner(config, plain=plain_mode(console)))
    return run_mode(mode, value, config, console, chat_factory, read, args.export)
