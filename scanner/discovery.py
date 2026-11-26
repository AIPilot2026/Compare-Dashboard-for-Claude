"""Finden von Projekten unterhalb der Wurzelordner."""

import os
from pathlib import Path

from .config import MAX_PROJECT_DEPTH, SKIP_DIRS
from .locations import is_link

MARKERS = (".claude", "CLAUDE.md", ".git")


def project_markers(entries) -> list[str]:
    names = {e.name.lower() for e in entries}
    return [m for m in MARKERS if m.lower() in names]


def find_projects(roots, max_depth: int = MAX_PROJECT_DEPTH) -> list[tuple[Path, list[str]]]:
    """Liefert (Projektpfad, gefundene Merkmale) für alle Projekte.

    - Jeder direkte Unterordner eines Wurzelordners gilt als Projekt.
    - Tiefer liegende Ordner gelten als Projekt, wenn sie .claude\\,
      CLAUDE.md oder .git enthalten.
    - In Projekte mit Merkmalen wird nicht weiter hinabgestiegen.
    """
    projects = []
    for root in roots:
        root = Path(root)
        if not root.is_dir():
            continue
        stack = [(root, 0)]
        while stack:
            current, depth = stack.pop()
            try:
                entries = list(os.scandir(current))
            except OSError:
                continue

            markers = project_markers(entries)
            if markers or depth == 1:
                projects.append((current, markers))
            if markers and current != root:
                continue

            if depth >= max_depth:
                continue
            for entry in entries:
                name = entry.name.lower()
                # Verknüpfte Ordner (Symlinks/Junctions) werden nicht betreten –
                # sie könnten aus dem Projekt-Ordner heraus auf andere Orte zeigen.
                if (entry.is_dir(follow_symlinks=False) and not is_link(Path(entry.path))
                        and name not in SKIP_DIRS and not name.startswith(".")):
                    stack.append((Path(entry.path), depth + 1))

    return sorted(projects, key=lambda p: str(p[0]).lower())
