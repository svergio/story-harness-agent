from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from rich.console import Console

from story_harness import __version__
from story_harness.config import load_config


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


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    console = Console()
    config = load_config(args.config)
    console.print(f"[bold cyan]story[/] mode [bold]{_mode(args)}[/]: not implemented yet")
    console.print(f"[dim]config: {config.source}[/]", soft_wrap=True)
    return 0
