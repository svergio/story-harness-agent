"""
Прогон LLM по фиксированному human-промпту: волшебная малина -> пирог -> ожил -> город -> сад ягодный.
Проверка сюжета без жёстких требований (адаптация колобка).
Запуск: pytest tests/test_llm_run_malina_pie.py -m llm -v
После успешного прогона сказка сохраняется в: stories/llm_test_malina_pie.md
"""
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

REQUEST = (
    "Пусть сделает сказку про то как в поле выросла волшебная малина, из которой повар сделал пирог, "
    "а пирог ожил и пошёл бродить по городу и пытался не быть съеденным, пока не нашёл сад ягодный и не остался там. "
    "Минут на 5-7 чтения."
)

PLOT_KEYWORDS = [
    ("малина", "ягода"),
    "пирог",
    ("город", "городской"),
    ("сад", "ягодный"),
    ("ожил", "ожила", "ожило"),
]


def _story_has_plot_keywords(text: str, min_groups: int = 3) -> bool:
    lower = (text or "").lower()
    found = 0
    for item in PLOT_KEYWORDS:
        if isinstance(item, tuple):
            if any(k in lower for k in item):
                found += 1
        else:
            if item in lower:
                found += 1
    return found >= min_groups


@pytest.mark.llm
def test_llm_run_malina_pie_plot():
    root = Path(__file__).resolve().parent.parent
    with tempfile.TemporaryDirectory(prefix="qwen_skazki_llm_test_") as tmp:
        out_md = Path(tmp) / "story.md"
        cmd = [
            sys.executable,
            str(root / "generate.py"),
            "--request", REQUEST,
            "--skip-script",
            "--max-attempts", "1",
            "--out", str(out_md),
        ]
        result = subprocess.run(cmd, cwd=str(root), capture_output=True, text=True, timeout=600, encoding="utf-8")
        assert result.returncode == 0, (result.stdout or "") + "\n" + (result.stderr or "")

        assert out_md.is_file(), "Файл сказки не создан"
        story = out_md.read_text(encoding="utf-8")
        assert len(story.strip()) > 200, "Сказка слишком короткая"

        assert _story_has_plot_keywords(story, min_groups=3), (
            f"В сказке ожидались минимум 3 группы сюжета из: малина/ягода, пирог, город, сад/ягодный, ожил. Текст: {story[:500]}..."
        )

        keep_path = root / "stories" / "llm_test_malina_pie.md"
        keep_path.parent.mkdir(parents=True, exist_ok=True)
        keep_path.write_text(story, encoding="utf-8")
        meta_src = out_md.with_suffix(out_md.suffix + ".meta.json")
        if meta_src.is_file():
            (root / "stories" / "llm_test_malina_pie.md.meta.json").write_text(
                meta_src.read_text(encoding="utf-8"), encoding="utf-8"
            )
