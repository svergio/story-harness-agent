from __future__ import annotations

import base64
import io

import pytest
from story_fake import PNG_B64

from story_harness.export import export_story, find_font, illustrated_markdown

STORY = "# Лиса и пропавшая звезда\n\n## Глава 1. Пропажа\n\nЖила-была **лисичка** Алиса.\n\n## Глава 2. Сова\n\nСова Марфа подарила Алисе перо.\n"
PROMPTS = "# Illustration prompts\n\n## ch2-1\n\n- chapter: 2\n- characters: marfa\n- prompt: old grey owl\n"


@pytest.fixture
def story(project):
    project.root.mkdir(parents=True)
    project.story.write_text(STORY, encoding="utf-8")
    return project


def test_illustrations_are_inlined_after_their_chapter_heading(story):
    assert illustrated_markdown(story) == STORY
    story.illustrations_dir.mkdir()
    (story.illustrations_dir / "prompts.md").write_text(PROMPTS, encoding="utf-8")
    (story.illustrations_dir / "01.png").write_bytes(base64.b64decode(PNG_B64))

    text = illustrated_markdown(story)
    assert "## Глава 2. Сова\n\n![ch2-1](illustrations/01.png)\n\nСова Марфа" in text
    assert text.count("![") == 1


def test_pdf_export_opens_and_keeps_cyrillic(story, config):
    pytest.importorskip("xhtml2pdf")
    pypdf = pytest.importorskip("pypdf")
    story.illustrations_dir.mkdir()
    (story.illustrations_dir / "prompts.md").write_text(PROMPTS, encoding="utf-8")
    (story.illustrations_dir / "01.png").write_bytes(base64.b64decode(PNG_B64))

    result = export_story(story, config, "pdf")

    assert result.path == story.pdf and story.pdf.stat().st_size > 0
    reader = pypdf.PdfReader(io.BytesIO(story.pdf.read_bytes()))
    assert len(reader.pages) >= 1
    if result.font is not None:
        text = "".join(page.extract_text() for page in reader.pages)
        assert "Лиса" in text and "Марфа" in text


def test_configured_font_must_exist(story, config, tmp_path):
    with pytest.raises(FileNotFoundError, match="export.font"):
        find_font(tmp_path / "missing.ttf")
    assert find_font(None) == find_font()


def test_md_export_returns_story_and_rejects_unknown_format(story, config):
    assert export_story(story, config, "md").path == story.story
    with pytest.raises(ValueError, match="unknown export format"):
        export_story(story, config, "docx")
