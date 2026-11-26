"""Zentrale Einstellungen: welche Ordner gescannt werden und welche nicht."""

import os
import sys
from pathlib import Path

HOME = Path.home()

# Globale Claude-Konfiguration des Users (Settings + globale .md-Dateien)
GLOBAL_DIR = HOME / ".claude"

# Vorschläge für die Ersteinrichtung: übliche Ordner für Projekte. Angeboten
# werden nur die, die es auf dem Rechner tatsächlich gibt.
PROJECT_ROOTS = [HOME / name for name in (
    "Projekte", "Projects", "projects", "Code", "code", "dev", "Developer", "src",
    "repos", os.path.join("source", "repos"), os.path.join("Documents", "GitHub"),
)]


def _managed_settings() -> list[Path]:
    """Orte, an denen ein Administrator Managed Settings ablegt – je Betriebssystem."""
    if sys.platform == "win32":
        return [Path(r"C:\Program Files\ClaudeCode\managed-settings.json"),
                Path(r"C:\ProgramData\ClaudeCode\managed-settings.json")]
    if sys.platform == "darwin":
        return [Path("/Library/Application Support/ClaudeCode/managed-settings.json")]
    return [Path("/etc/claude-code/managed-settings.json")]


# Mögliche Orte für Managed Settings (vom Administrator vorgegeben)
MANAGED_SETTINGS = _managed_settings()

# Ordner, die beim Suchen übersprungen werden (Kleinschreibung)
SKIP_DIRS = {
    "node_modules", ".git", ".venv", "venv", "env", "__pycache__",
    "dist", "build", "out", "target", ".next", ".idea", ".vscode",
    ".pytest_cache", ".mypy_cache", ".tox", "bin", "obj",
    "beispieldaten",  # Demo-Daten des Dashboards, keine echten Projekte
}

# Wie tief unterhalb eines Wurzelordners nach Projekten gesucht wird
MAX_PROJECT_DEPTH = 3

# Wie tief innerhalb eines Projekts nach Unterordner-CLAUDE.md gesucht wird
MAX_SUBDIR_DEPTH = 6

# Maximale Zeichenzahl, die von einer .md-Datei in scan.json übernommen wird
MAX_MD_CHARS = 200_000

# Größere .md-Dateien werden gar nicht gelesen (wichtig bei Netzlaufwerken)
MAX_MD_BYTES = 2 * 1024 * 1024


def _default_data_dir() -> Path:
    """Eigene Daten des Dashboards – bewusst NICHT im Projektordner.

    Dort würden KI-Agenten, die am Dashboard arbeiten, und Git die
    gesammelten Inhalte aller Projekte sehen. Überschreibbar mit der
    Umgebungsvariable DASHBOARD_DATA_DIR.
    """
    override = os.environ.get("DASHBOARD_DATA_DIR")
    if override:
        return Path(override)
    if os.environ.get("LOCALAPPDATA"):                          # Windows
        return Path(os.environ["LOCALAPPDATA"]) / "Dashboard für Claude"
    if sys.platform == "darwin":                                # macOS
        return HOME / "Library" / "Application Support" / "Dashboard für Claude"
    base = os.environ.get("XDG_DATA_HOME") or str(HOME / ".local" / "share")   # Linux
    return Path(base) / "dashboard-fuer-claude"


DATA_DIR = _default_data_dir()

# Früherer Speicherort (bis Version 0.1) – wird beim Start übernommen
LEGACY_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
