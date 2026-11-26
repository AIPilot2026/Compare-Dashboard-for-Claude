"""Sammeln der Claude-relevanten Markdown-Dateien."""

import os
from pathlib import Path

from .config import MAX_MD_BYTES, MAX_MD_CHARS, MAX_SUBDIR_DEPTH, SKIP_DIRS
from .fileinfo import file_meta, read_text
from .locations import inside, is_link, is_online_only

# (Kategorie, Muster relativ zu ~/.claude)
GLOBAL_PATTERNS = [
    ("memory", "CLAUDE.md"),
    ("rules", "rules/**/*.md"),
    ("agents", "agents/*.md"),
    ("commands", "commands/**/*.md"),
    ("skills", "skills/*/SKILL.md"),
    # Automatisches Gedächtnis von Claude je Projekt
    ("memory_auto", "projects/*/memory/**/*.md"),
]

# (Kategorie, Muster relativ zum Projektordner)
PROJECT_PATTERNS = [
    ("memory", "CLAUDE.md"),
    ("memory", ".claude/CLAUDE.md"),
    ("memory_local", "CLAUDE.local.md"),
    ("rules", ".claude/rules/**/*.md"),
    ("agents", ".claude/agents/*.md"),
    ("commands", ".claude/commands/**/*.md"),
    ("skills", ".claude/skills/*/SKILL.md"),
]


def parse_frontmatter(text: str) -> dict:
    """Einfaches Auslesen von 'schluessel: wert'-Zeilen im YAML-Kopf."""
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end == -1:
        return {}
    result = {}
    for line in text[3:end].splitlines():
        if ":" in line and not line.startswith((" ", "\t")):
            key, _, value = line.partition(":")
            result[key.strip()] = value.strip().strip('"').strip("'")
    return result


def first_heading(text: str) -> str | None:
    for line in text.splitlines():
        if line.startswith("#"):
            return line.lstrip("#").strip() or None
    return None


def describe_md(path: Path, base: Path, category: str) -> dict:
    entry = {
        "category": category,
        "path": str(path),
        "relative": path.relative_to(base).as_posix(),
    }
    # Cloud-Platzhalter nicht lesen – sonst würde die Datei heruntergeladen
    if is_online_only(path):
        entry["skipped"] = "nur online verfügbar – nicht heruntergeladen"
        return entry
    try:
        size = path.stat().st_size
    except OSError as exc:
        entry["error"] = f"Datei nicht lesbar: {exc}"
        return entry
    if size > MAX_MD_BYTES:
        entry.update({"size": size,
                      "skipped": f"zu groß ({size // 1024} KB) – nicht gelesen"})
        return entry
    try:
        entry.update(file_meta(path))
    except OSError as exc:
        entry["error"] = f"Datei nicht lesbar: {exc}"
        return entry

    text, error = read_text(path)
    if error:
        entry["error"] = error
        return entry

    frontmatter = parse_frontmatter(text)
    entry.update({
        "lines": text.count("\n") + (1 if text and not text.endswith("\n") else 0),
        "title": frontmatter.get("name") or first_heading(text),
        "frontmatter": frontmatter,
        "content": text[:MAX_MD_CHARS],
        "truncated": len(text) > MAX_MD_CHARS,
    })
    return entry


def keep_dir(parent: Path, name: str) -> bool:
    lower = name.lower()
    if lower in SKIP_DIRS:
        return False
    # .claude\worktrees enthält komplette Kopien des Projekts
    if lower == "worktrees" and parent.name.lower() == ".claude":
        return False
    return True


def walk_md(base: Path, max_depth: int = MAX_SUBDIR_DEPTH) -> list[tuple[Path, str]]:
    """Alle .md-Dateien unterhalb von base mit Kategorie.

    CLAUDE.md in Unterordnern → "memory_subdir", alle anderen → "other".
    Dateien, die schon über die Muster erfasst wurden, filtert collect_markdown.
    """
    found = []
    base_depth = len(base.parts)
    for current, dirs, files in os.walk(base, followlinks=False):
        cur = Path(current)
        depth = len(cur.parts) - base_depth
        # Verknüpfte Ordner (Symlinks/Junctions) nicht betreten
        dirs[:] = [d for d in dirs if keep_dir(cur, d) and depth < max_depth and not is_link(cur / d)]
        for name in files:
            if not name.lower().endswith(".md"):
                continue
            is_subdir_memory = name.lower() == "claude.md" and cur != base
            found.append((cur / name, "memory_subdir" if is_subdir_memory else "other"))
    return sorted(found)


def collect_markdown(base: Path, patterns, include_all: bool = False) -> list[dict]:
    if not base.is_dir():
        return []
    seen = set()
    entries = []

    def add(path: Path, category: str):
        # Verknüpfungen und Dateien, die (aufgelöst) außerhalb des Ordners liegen,
        # werden nie gelesen – sie könnten z. B. auf private Schlüssel zeigen.
        if is_link(path) or not inside(path, base):
            return
        key = str(path.resolve()).lower()
        if key in seen or not path.is_file():
            return
        seen.add(key)
        entries.append(describe_md(path, base, category))

    for category, pattern in patterns:
        for path in sorted(base.glob(pattern)):
            add(path, category)

    if include_all:
        for path, category in walk_md(base):
            add(path, category)

    return entries
