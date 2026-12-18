"""Settings-Dateien an der falschen Stelle finden.

Claude Code liest Projekt-Einstellungen nur aus
    <Projekt>/.claude/settings.json        (Projekt, geteilt)
    <Projekt>/.claude/settings.local.json  (Lokal, nur dieser Rechner)

Häufige Versehen, die hier erkannt werden:
  - die Datei liegt direkt im Projektordner (<Projekt>/settings.json),
  - der Ordner heißt „claude“ statt „.claude“, oder .claude ist doppelt verschachtelt,
  - die Datei in .claude ist anders benannt (settings.js, settings.json.txt,
    Sicherungen wie settings_ALT.json …).

Solche Dateien wirken nicht – ihre Hooks und Rechte gelten also nicht, auch wenn
sie danach aussehen. Gelesen werden nur kleine Dateien, nie Verknüpfungen.
"""

import json
from pathlib import Path

from .fileinfo import read_text
from .locations import is_link
from .settings import strip_jsonc

VALID_NAMES = {"settings.json", "settings.local.json"}
MAX_BYTES = 512_000
# Schlüssel, an denen man eine Claude-Settings-Datei erkennt (für Dateien außerhalb von .claude:
# eine beliebige settings.json im Projektordner kann auch zu einem ganz anderen Programm gehören)
CLAUDE_KEYS = {"permissions", "hooks", "enabledPlugins", "extraKnownMarketplaces", "statusLine",
               "apiKeyHelper", "outputStyle", "enableAllProjectMcpServers", "enabledMcpjsonServers",
               "disabledMcpjsonServers", "includeCoAuthoredBy", "cleanupPeriodDays"}


def _read_json(path: Path):
    """Inhalt als dict oder None (zu groß, unlesbar, kein JSON-Objekt)."""
    try:
        if path.stat().st_size > MAX_BYTES:
            return None
    except OSError:
        return None
    text, error = read_text(path)
    if error:
        return None
    for candidate in (text, strip_jsonc(text)):
        try:
            data = json.loads(candidate)
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            continue
    return None


def _contents(data) -> tuple[list[str], int, bool]:
    """(Beschreibung des Inhalts, Anzahl Hooks, enthält Rechte?)"""
    if not isinstance(data, dict):
        return [], 0, False
    hooks = 0
    for groups in (data.get("hooks") or {}).values() if isinstance(data.get("hooks"), dict) else []:
        for grp in groups if isinstance(groups, list) else []:
            if isinstance(grp, dict) and isinstance(grp.get("hooks"), list):
                hooks += len(grp["hooks"])
    perms = data.get("permissions")
    has_perms = isinstance(perms, dict) and any(perms.get(k) for k in ("allow", "ask", "deny", "defaultMode"))
    parts = []
    if hooks:
        parts.append(f"{hooks} Hook{'s' if hooks != 1 else ''}")
    if has_perms:
        parts.append("Rechte")
    others = [k for k in data if k not in ("hooks", "permissions")]
    if others:
        parts.append("weitere Einstellungen (" + ", ".join(others[:4]) + (" …" if len(others) > 4 else "") + ")")
    return parts, hooks, has_perms


def _is_settings_name(name: str) -> bool:
    low = name.lower()
    return "setting" in low and not low.endswith(".dashboard-tmp")


def find_misplaced(project: Path) -> list[dict]:
    """Settings-Dateien eines Projekts, die Claude Code nicht liest."""
    project = Path(project)
    found = []
    claude_dir = project / ".claude"

    def add(path: Path, kind: str, require_claude_keys: bool):
        if is_link(path) or not path.is_file():
            return
        data = _read_json(path)
        if require_claude_keys and not (isinstance(data, dict) and CLAUDE_KEYS & set(data)):
            return
        parts, hooks, has_perms = _contents(data)
        name = path.name.lower()
        expected_name = "settings.local.json" if "local" in name else "settings.json"
        expected = claude_dir / expected_name
        found.append({
            "path": str(path),
            "relative": path.relative_to(project).as_posix(),
            "kind": kind,
            "expected": str(expected),
            "expected_relative": f".claude/{expected_name}",
            "expected_exists": expected.is_file(),
            "readable": data is not None,
            "contents": parts,
            "hooks": hooks,
            "has_permissions": has_perms,
        })

    # 1) direkt im Projektordner
    for name in sorted(VALID_NAMES):
        add(project / name, "root", True)

    # 2) Ordner „claude“ ohne Punkt, oder .claude doppelt verschachtelt
    for folder, kind in ((project / "claude", "folder"), (claude_dir / ".claude", "nested")):
        if folder.is_dir() and not is_link(folder):
            for name in sorted(VALID_NAMES):
                add(folder / name, kind, kind == "folder")

    # 3) in .claude, aber anders benannt
    if claude_dir.is_dir() and not is_link(claude_dir):
        try:
            entries = sorted(claude_dir.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            entries = []
        for path in entries:
            if path.name in VALID_NAMES or not _is_settings_name(path.name):
                continue
            add(path, "name", False)
    return found


def describe(m: dict) -> tuple[str, str, str, str]:
    """(Stufe, Titel, Nachricht, Vorschlag) für einen Befund."""
    what = ", ".join(m["contents"]) if m["contents"] else ("keine lesbaren Einstellungen"
                                                           if not m["readable"] else "keine Einträge")
    reason = {
        "root": "liegt direkt im Projektordner",
        "folder": "liegt im Ordner „claude“ (ohne Punkt)",
        "nested": "liegt in einem doppelten Ordner „.claude/.claude“",
        "name": "hat einen anderen Namen als „settings.json“ oder „settings.local.json“",
    }[m["kind"]]
    message = (f"„{m['relative']}“ {reason}. Claude Code liest Projekt-Einstellungen nur aus "
               f"„.claude/settings.json“ und „.claude/settings.local.json“ – diese Datei wird nicht gelesen, "
               f"ihr Inhalt ist nicht wirksam (enthält: {what}).")
    if m["kind"] == "name":
        if m["expected_exists"]:
            level = "info"
            title = "Settings-Datei wird nicht gelesen"
            suggestion = ("Ist es eine Sicherungskopie, ist alles in Ordnung – dann „Ist Absicht“ anhaken. "
                          f"Sonst „Richtig ablegen …“: Die Datei wird zu „{m['expected_relative']}“, die "
                          "vorhandene wird dabei umbenannt – oder die Einträge von Hand übernehmen.")
        else:
            level = "warning"
            title = "Settings-Datei falsch benannt"
            suggestion = f"„Richtig ablegen …“ benennt sie in „{m['expected_relative']}“ um."
    else:
        level = "warning" if (m["hooks"] or m["has_permissions"]) else "info"
        title = "Settings-Datei an falscher Stelle"
        suggestion = (f"„Richtig ablegen …“ verschiebt sie nach „{m['expected_relative']}“; die dort vorhandene "
                      "Datei wird dabei umbenannt und wirkt danach nicht mehr. Alternativ die Einträge von Hand "
                      "übernehmen." if m["expected_exists"]
                      else f"„Richtig ablegen …“ verschiebt die Datei nach „{m['expected_relative']}“.")
    return level, title, message, suggestion
