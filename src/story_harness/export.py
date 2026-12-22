from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

import markdown

from story_harness.config import StoryConfig, project_root
from story_harness.domain import StoryProject
from story_harness.images import read_scenes, scene_path

FONT_FAMILY = "StoryFont"
FORMATS = ("md", "pdf")
FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "/usr/local/share/fonts/DejaVuSans.ttf",
    "~/.local/share/fonts/DejaVuSans.ttf",
    "~/Library/Fonts/DejaVuSans.ttf",
    "/Library/Fonts/DejaVuSans.ttf",
    "/opt/homebrew/share/fonts/DejaVuSans.ttf",
    "C:/Windows/Fonts/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
    "/usr/share/fonts/liberation-serif/LiberationSerif-Regular.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSerif.ttf",
    "/System/Library/Fonts/Supplemental/Georgia.ttf",
    "/System/Library/Fonts/Supplemental/Times New Roman.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
    "C:/Windows/Fonts/georgia.ttf",
    "C:/Windows/Fonts/arial.ttf",
)
CSS = """
@page {{ size: a5; margin: 1.6cm 1.5cm; }}
{faces}
body {{ font-family: {family}; font-size: 11pt; line-height: 1.45; }}
h1 {{ font-family: {family}; font-size: 20pt; text-align: center; margin-bottom: 18pt; }}
h2 {{ font-family: {family}; font-size: 14pt; margin-top: 16pt; -pdf-keep-with-next: true; }}
p {{ font-family: {family}; margin: 0 0 6pt 0; text-align: justify; }}
img {{ width: 100%; margin: 6pt 0; }}
"""
FACE_STYLES = ("", "font-weight: bold;", "font-style: italic;", "font-weight: bold; font-style: italic;")


@dataclass(frozen=True)
class Export:
    path: Path
    font: Path | None = None


def find_font(configured: Path | None = None) -> Path | None:
    if configured:
        path = configured.expanduser()
        path = path if path.is_absolute() else project_root() / path
        if not path.is_file():
            raise FileNotFoundError(f"export.font {path} does not exist")
        return path
    return next((p for p in (Path(c).expanduser() for c in FONT_CANDIDATES) if p.is_file()), None)


def illustrated_markdown(project: StoryProject) -> str:
    text = project.story.read_text(encoding="utf-8")
    pictures: dict[int | None, list[str]] = {}
    for number, scene in enumerate(read_scenes(project), 1):
        path = scene_path(project, number)
        if path.is_file():
            pictures.setdefault(scene.chapter, []).append(f"![{scene.id}]({path.relative_to(project.root).as_posix()})")
    if not pictures:
        return text
    head, *chapters = re.split(r"^(?=## )", text, flags=re.MULTILINE)
    parts = [head]
    for number, section in enumerate(chapters, 1):
        images = pictures.pop(number, [])
        heading, _, body = section.partition("\n")
        parts.append(f"{heading}\n\n" + "\n\n".join(images) + f"\n{body}" if images else section)
    leftover = [image for images in pictures.values() for image in images]
    if leftover:
        parts.append("\n\n" + "\n\n".join(leftover) + "\n")
    return "".join(parts)


def story_html(text: str, font: Path | None) -> str:
    family = FONT_FAMILY if font else "Times-Roman"
    faces = "\n".join(f'@font-face {{ font-family: {FONT_FAMILY}; src: url("{font.as_posix()}"); {style} }}' for style in FACE_STYLES) if font else ""
    body = markdown.markdown(text, extensions=["extra", "sane_lists"])
    css = CSS.format(faces=faces, family=family)
    return f'<html><head><meta charset="utf-8"><style>{css}</style></head><body>{body}</body></html>'


def _resource_policy(project: StoryProject, font: Path | None) -> dict:
    try:
        from xhtml2pdf.config.resources import ResourceAccessPolicy
    except ImportError:
        return {}
    roots = (font.parent,) if font else ()
    return {"resource_policy": ResourceAccessPolicy(base_dir=project.root, extra_roots=roots, allow_remote=False)}


def export_pdf(project: StoryProject, config: StoryConfig) -> Export:
    try:
        from xhtml2pdf import pisa
    except ImportError:
        raise RuntimeError("PDF export needs the pdf extra: pip install -e '.[pdf]'") from None
    if not project.story.is_file():
        raise FileNotFoundError(f"{project.slug} has no story.md yet")
    font = find_font(config.export.font)
    html = story_html(illustrated_markdown(project), font)
    logging.getLogger("xhtml2pdf").setLevel(logging.ERROR)
    with project.pdf.open("wb") as out:
        result = pisa.CreatePDF(html, dest=out, encoding="utf-8", path=str(project.story), **_resource_policy(project, font))
    if result.err:
        raise RuntimeError(f"xhtml2pdf reported {result.err} error(s) for {project.pdf}")
    return Export(project.pdf, font)


def export_story(project: StoryProject, config: StoryConfig, fmt: str = "pdf") -> Export:
    if fmt not in FORMATS:
        raise ValueError(f"unknown export format {fmt!r}; use one of {', '.join(FORMATS)}")
    if fmt == "pdf":
        return export_pdf(project, config)
    if not project.story.is_file():
        raise FileNotFoundError(f"{project.slug} has no story.md yet")
    return Export(project.story)
