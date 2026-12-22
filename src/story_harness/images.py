from __future__ import annotations

import base64
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from langchain_core.messages import HumanMessage

from story_harness import bible
from story_harness.config import StoryConfig
from story_harness.domain import StoryProject
from story_harness.llm import make_chat, message_text

log = logging.getLogger(__name__)

PROMPTS_FILE = "illustrations/prompts.md"
DEFAULT_STYLE = "children's book illustration, soft watercolor, warm light"
SHEET_SUFFIX = "character sheet, front view, side view, plain white background"
VISION_QUESTION = "Does the image show: {tokens}? Answer only yes or no."
FIELD = re.compile(r"^-\s*(\w+):\s*(.*?)\s*$", re.MULTILINE)
FETCH_TIMEOUT = 120

Emit = Callable[..., None]


@dataclass(frozen=True)
class ScenePrompt:
    id: str
    chapter: int | None
    characters: tuple[str, ...]
    prompt: str


@dataclass(frozen=True)
class ImageJob:
    kind: str
    id: str
    prompt: str
    path: Path
    tokens: tuple[str, ...]


def parse_prompts(text: str) -> list[ScenePrompt]:
    scenes = []
    for block_id, block in bible.LOCK_BLOCK.findall(text):
        fields = dict(FIELD.findall(block))
        prompt = fields.get("prompt", "").strip()
        if not prompt:
            continue
        chapter = fields.get("chapter", "").strip()
        characters = tuple(c.strip() for c in fields.get("characters", "").split(",") if c.strip())
        scenes.append(ScenePrompt(block_id, int(chapter) if chapter.isdigit() else None, characters, prompt))
    return scenes


def read_scenes(project: StoryProject) -> list[ScenePrompt]:
    path = project.root / PROMPTS_FILE
    return parse_prompts(path.read_text(encoding="utf-8")) if path.is_file() else []


def scene_path(project: StoryProject, number: int) -> Path:
    return project.illustrations_dir / f"{number:02d}.png"


def image_jobs(project: StoryProject) -> list[ImageJob]:
    lock = bible.read_visual_lock(project) if project.visual_lock.is_file() else {}
    style = lock.pop(bible.STYLE_ID, DEFAULT_STYLE)
    scenes = read_scenes(project)
    scene_chars = {cid for scene in scenes for cid in scene.characters}
    billing = {}
    try:
        billing = {card.id: card.billing.value for card in bible.read_characters(project)}
    except (OSError, ValueError):
        billing = {}
    jobs = [
        ImageJob("sheet", cid, f"{style}, {tokens}, {SHEET_SUFFIX}", project.character_sheets_dir / f"{cid}.png", (tokens,))
        for cid, tokens in lock.items()
        if billing.get(cid, "main") != "supporting" or cid in scene_chars
    ]
    for number, scene in enumerate(scenes, 1):
        tokens = tuple(lock[c] for c in scene.characters if c in lock)
        jobs.append(ImageJob("scene", scene.id, scene.prompt, scene_path(project, number), tokens))
    return jobs


def images_complete(project: StoryProject) -> bool:
    jobs = image_jobs(project)
    return bool(jobs) and all(job.path.is_file() for job in jobs)


def make_image_client(config: StoryConfig) -> Any:
    from openai import OpenAI

    if not config.runtime.llm_base_url:
        raise RuntimeError("LLM_BASE_URL is not set; images need an OpenAI-compatible /v1/images/generations endpoint")
    return OpenAI(base_url=config.runtime.llm_base_url, api_key=config.runtime.llm_api_key or "not-set")


def _download(url: str) -> bytes:
    if url.startswith("data:"):
        return base64.b64decode(url.split(",", 1)[1])
    if urlparse(url).scheme not in ("http", "https"):
        raise ValueError(f"unsupported image url scheme: {url[:40]}")
    response = httpx.get(url, timeout=FETCH_TIMEOUT, follow_redirects=True)
    response.raise_for_status()
    return response.content


def fetch_image(client: Any, model: str, prompt: str, size: str) -> bytes:
    response = client.images.generate(model=model, prompt=prompt, size=size, response_format="b64_json")
    item = response.data[0]
    encoded = getattr(item, "b64_json", None)
    if encoded:
        return base64.b64decode(encoded)
    url = getattr(item, "url", None)
    if url:
        return _download(url)
    raise ValueError("image response has neither b64_json nor url")


def vision_matches(chat: Any, image: bytes, tokens: tuple[str, ...]) -> bool:
    question = VISION_QUESTION.format(tokens="; ".join(tokens))
    data_url = "data:image/png;base64," + base64.b64encode(image).decode("ascii")
    content = [{"type": "text", "text": question}, {"type": "image_url", "image_url": {"url": data_url}}]
    answer = message_text(chat.invoke([HumanMessage(content=content)])).strip().lower()
    return not answer.startswith("no")


def _vision_chat(config: StoryConfig, chat_factory: Callable[..., Any]) -> Any:
    if not (config.pipeline.vision_check and config.models.vision):
        return None
    try:
        return chat_factory(config.models.vision, max_tokens=16, base_url=config.runtime.llm_base_url, api_key=config.runtime.llm_api_key)
    except Exception as exc:  # noqa: BLE001
        log.warning("vision check off: %s", exc)
        return None


def _checked(vision: Any, image: bytes, job: ImageJob) -> bool:
    if vision is None or not job.tokens:
        return True
    try:
        return vision_matches(vision, image, job.tokens)
    except Exception as exc:  # noqa: BLE001
        log.warning("vision check failed for %s: %s", job.id, exc)
        return True


def generate_images(
    project: StoryProject,
    config: StoryConfig,
    client: Any = None,
    chat_factory: Callable[..., Any] = make_chat,
    vision: Any = None,
    emit: Emit | None = None,
) -> dict[str, Any]:
    emit = emit or (lambda event, **data: None)
    model = config.models.image
    if not model:
        raise ValueError("models.image is not set")
    client = client or make_image_client(config)
    vision = vision or _vision_chat(config, chat_factory)
    size = config.pipeline.image_size
    written, failed, mismatched = [], [], []
    for job in image_jobs(project):
        if job.path.is_file():
            continue
        rel = job.path.relative_to(project.root).as_posix()
        try:
            image = fetch_image(client, model, job.prompt, size)
            regenerated = not _checked(vision, image, job)
            if regenerated:
                mismatched.append(job.id)
                emit("vision_mismatch", id=job.id, tokens=list(job.tokens))
                image = fetch_image(client, model, job.prompt, size)
            job.path.parent.mkdir(parents=True, exist_ok=True)
            job.path.write_bytes(image)
        except Exception as exc:  # noqa: BLE001
            failed.append(f"{job.id}: {exc}")
            emit("image", kind=job.kind, id=job.id, path=rel, ok=False, error=str(exc))
            continue
        written.append(rel)
        emit("image", kind=job.kind, id=job.id, path=rel, ok=True, regenerated=regenerated)
    return {"files": written, "failed": failed, "mismatched": mismatched}
