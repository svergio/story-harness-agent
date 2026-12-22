from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from rich.console import Console
from rich.panel import Panel
from rich.text import Text
from story_fake import StoryFake

from story_harness.config import EmbeddingsConfig, load_config
from story_harness.decisions import DecisionsClient
from story_harness.pipeline import Runtime, create_project, run_all
from story_harness.ui import Renderer, banner, status_text


def main() -> int:
    work = Path(os.environ["STORY_DEMO_ROOT"])
    config = load_config(
        work / "config" / "story.yaml",
        env={"DECISIONS_ENABLED": "0", "LLM_BASE_URL": "http://127.0.0.1:8080/v1"},
        root=work,
    )
    config = config.model_copy(update={"models": config.models.model_copy(update={"embeddings": EmbeddingsConfig(backend="none")})})
    width = int(os.environ.get("COLUMNS", "100"))
    height = int(os.environ.get("LINES", "40"))
    console = Console(force_terminal=True, color_system="truecolor", width=width, height=height)
    console.print(banner(config))
    console.print("[dim]Type an idea to start a story, or /help.[/dim]")
    time.sleep(0.9)
    console.print("[bold cyan]story>[/bold cyan] короткая сказка про лису")
    time.sleep(0.45)

    def on_event(event: dict) -> None:
        renderer(event)
        kind = event.get("event")
        time.sleep(0.32 if kind in {"llm", "tool", "stage_start", "verdict"} else 0.12)

    renderer = Renderer(console, live=True)
    project = create_project(config, "короткая сказка про лису")
    runtime = Runtime(
        config=config,
        chat_factory=StoryFake().factory,
        services={"mcp_tools": ()},
        decisions=DecisionsClient(None),
        on_event=on_event,
    )
    state = run_all(project, runtime)
    renderer.close()
    story = state.project.story
    shown = story.relative_to(work) if story.is_relative_to(work) else Path("stories") / state.project.slug / "story.md"
    console.print(Panel(
        Text.assemble(("story ", "dim"), (state.project.slug, "bold"), "  ", status_text(state.status.value if state.status else None), "\n", ("story written: ", "green"), str(shown)),
        border_style="cyan",
        padding=(0, 1),
    ))
    time.sleep(1.6)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
