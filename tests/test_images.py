from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage
from story_fake import CHARACTERS, FakeImages, character_card

from story_harness import bible
from story_harness.images import SHEET_SUFFIX, generate_images, image_jobs, images_complete, parse_prompts

PROMPTS = """# Illustration prompts

## ch1-1

- chapter: 1
- characters: alisa
- place: home-burrow
- prompt: soft watercolor, small red fox cub, green scarf, white tail tip, looking up at the sky, wide shot

## ch2-1

- chapter: 2
- characters: alisa, marfa
- prompt: soft watercolor, two friends in a forest
"""


def locked_project(project, prompts: str | None = PROMPTS):
    project.characters_dir.mkdir(parents=True)
    for cid in CHARACTERS:
        project.character_card(cid).write_text(character_card(cid), encoding="utf-8")
    bible.write_visual_lock(project, style=("soft watercolor", "warm light"))
    if prompts:
        project.illustrations_dir.mkdir()
        (project.illustrations_dir / "prompts.md").write_text(prompts, encoding="utf-8")
    return bible.read_visual_lock(project)


class Vision:
    def __init__(self, answers: list[str]) -> None:
        self.answers = answers
        self.questions: list[Any] = []

    def invoke(self, messages: list[Any]) -> AIMessage:
        self.questions.append(messages[0].content)
        return AIMessage(content=self.answers.pop(0) if self.answers else "yes")


def test_parse_prompts_reads_chapter_characters_and_prompt():
    scenes = parse_prompts(PROMPTS)
    assert [(s.id, s.chapter, s.characters) for s in scenes] == [("ch1-1", 1, ("alisa",)), ("ch2-1", 2, ("alisa", "marfa"))]


def test_character_sheets_first_with_verbatim_tokens(config, project):
    lock = locked_project(project)
    client = FakeImages()
    events: list[tuple[str, dict]] = []
    cfg = config.model_copy(update={"pipeline": config.pipeline.model_copy(update={"vision_check": False})})

    result = generate_images(project, cfg, client=client, emit=lambda event, **data: events.append((event, data)))

    assert sorted(p.name for p in project.character_sheets_dir.glob("*.png")) == ["alisa.png", "marfa.png"]
    assert [p.name for p in sorted(project.illustrations_dir.glob("*.png"))] == ["01.png", "02.png"]
    assert result["files"][:2] == ["character-sheets/alisa.png", "character-sheets/marfa.png"]
    prompts = [call["prompt"] for call in client.calls]
    for cid in CHARACTERS:
        sheet = next(p for p in prompts if SHEET_SUFFIX in p and lock[cid] in p)
        assert sheet.startswith(lock[bible.STYLE_ID] + ", " + lock[cid])
    assert client.calls[0]["response_format"] == "b64_json" and client.calls[0]["size"] == "1024x1024"
    assert [data["kind"] for _, data in events] == ["sheet", "sheet", "scene", "scene"]
    assert images_complete(project)
    assert (project.character_sheets_dir / "alisa.png").read_bytes().startswith(b"\x89PNG")


def test_url_responses_are_accepted_and_existing_images_are_kept(config, project):
    locked_project(project, prompts=None)
    project.character_sheets_dir.mkdir()
    (project.character_sheets_dir / "alisa.png").write_bytes(b"keep")
    client = FakeImages(url=True)
    cfg = config.model_copy(update={"pipeline": config.pipeline.model_copy(update={"vision_check": False})})

    assert generate_images(project, cfg, client=client)["files"] == ["character-sheets/marfa.png"]
    assert (project.character_sheets_dir / "alisa.png").read_bytes() == b"keep"
    assert (project.character_sheets_dir / "marfa.png").read_bytes().startswith(b"\x89PNG")


def test_vision_mismatch_regenerates_once(config, project):
    lock = locked_project(project, prompts=None)
    client, vision = FakeImages(), Vision(["no", "yes"])

    result = generate_images(project, config, client=client, vision=vision)

    assert result["mismatched"] == ["alisa"]
    assert len(client.calls) == 3
    assert lock["alisa"] in vision.questions[0][0]["text"]
    assert vision.questions[0][1]["image_url"]["url"].startswith("data:image/png;base64,")


def test_jobs_need_visual_lock(project):
    assert image_jobs(project) == []
    assert not images_complete(project)
