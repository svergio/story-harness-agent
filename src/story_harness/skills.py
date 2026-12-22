from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import yaml

FRONTMATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.DOTALL)
SKILL_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    path: Path


def parse_frontmatter(text: str) -> tuple[dict, str]:
    match = FRONTMATTER.match(text)
    if not match:
        return {}, text
    try:
        meta = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError:
        meta = {}
    return (meta if isinstance(meta, dict) else {}), text[match.end() :]


class SkillLibrary:
    def __init__(self, root: Path, allow: Iterable[str] | None = None) -> None:
        self.root = root.resolve()
        self.allow = None if allow is None else frozenset(allow)

    def list(self) -> list[Skill]:
        if not self.root.is_dir():
            return []
        found = (self._read(path) for path in sorted(self.root.glob("*/SKILL.md")))
        return [skill for skill in found if skill is not None]

    def _read(self, path: Path) -> Skill | None:
        resolved = path.resolve()
        # Symlinked skill dirs or files that point outside the repo skills/ folder are ignored.
        if resolved.parent.parent != self.root:
            return None
        meta, _ = parse_frontmatter(resolved.read_text(encoding="utf-8", errors="replace"))
        name = str(meta.get("name") or path.parent.name).strip()
        if not SKILL_NAME.match(name) or (self.allow is not None and name not in self.allow):
            return None
        return Skill(name=name, description=str(meta.get("description") or "").strip(), path=resolved)

    def get(self, name: str) -> Skill:
        wanted = (name or "").strip()
        for skill in self.list():
            if skill.name == wanted:
                return skill
        available = ", ".join(skill.name for skill in self.list()) or "none"
        raise FileNotFoundError(f"unknown skill {wanted!r}; available: {available}")

    def references(self, name: str) -> list[str]:
        folder = self.get(name).path.parent / "references"
        return sorted(p.stem for p in folder.glob("*.md") if p.resolve().parent == folder.resolve()) if folder.is_dir() else []

    def load(self, name: str, max_chars: int = 24_000, ref: str = "") -> str:
        skill = self.get(name)
        ref = (ref or "").strip()
        if ref:
            refs = self.references(name)
            if ref not in refs:
                raise FileNotFoundError(f"skill {skill.name!r} has no reference {ref!r}; available: {', '.join(refs) or 'none'}")
            body = (skill.path.parent / "references" / f"{ref}.md").read_text(encoding="utf-8", errors="replace")
            text = f"# Skill `{skill.name}` reference `{ref}`\n\n{body.strip()}\n"
        else:
            _, body = parse_frontmatter(skill.path.read_text(encoding="utf-8", errors="replace"))
            text = f"# Skill `{skill.name}`\n\n{body.strip()}\n"
            refs = self.references(name)
            if refs:
                text += f"\nReferences (load_skill with ref): {', '.join(refs)}\n"
        if len(text) > max_chars:
            text = text[: max_chars - 40].rstrip() + "\n\n[skill truncated]\n"
        return text

    def catalog_block(self) -> str:
        skills = self.list()
        if not skills:
            return ""
        lines = ["## Skills", "Call `load_skill(name)` to read a skill before the work it covers."]
        lines += [f"- `{s.name}`: {s.description}" if s.description else f"- `{s.name}`" for s in skills]
        return "\n".join(lines)

    def preload_block(self, names: Iterable[str]) -> str:
        known = {skill.name for skill in self.list()}
        return "\n\n---\n\n".join(self.load(name) for name in names if name in known)
