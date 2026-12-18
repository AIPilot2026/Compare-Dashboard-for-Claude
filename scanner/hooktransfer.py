"""Hooks zwischen Settings-Dateien kopieren oder verschieben.

Gleiche Sicherheitsregeln wie bei den Korrekturen (fixes.py):
  - erst Vorschau (Vorher/Nachher je Datei), geschrieben wird nur nach Zustimmung
    und nur genau das, was in der Vorschau gezeigt wurde (Prüfsumme je Datei),
  - Dateien dürfen sich seit dem Scan nicht verändert haben,
  - Sicherungskopie vor jedem Schreiben, Eintrag im Änderungsprotokoll, Rückgängig,
  - nie Managed Settings, nie Verknüpfungen (Symlinks/Junctions).

Ziel ist je Projekt wahlweise die geteilte Datei ``.claude/settings.json``
(„Projekt“) oder ``.claude/settings.local.json`` („Lokal“), oder die globale
``settings.json``. Fehlt die Zieldatei, wird sie angelegt; Rückgängig löscht sie dann wieder.
"""

import copy
import os
from pathlib import Path

from .fileinfo import read_text
from .fixes import FixError, dump_settings, line_diff, parse_settings_text, sha256_bytes, sha256_text
from .hooks import describe_hook, hook_sha
from .locations import classify, is_link
from .settings import mask_secrets

MODES = {"copy": "kopieren", "move": "verschieben"}
TARGET_FILES = {"project": "settings.json", "local": "settings.local.json"}
LAYER = {"global": "Global", "project": "Projekt", "local": "Lokal"}


def _norm(path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def settings_index(scan: dict) -> dict:
    """Alle Settings-Dateien aus dem Scan (ohne Managed): normierter Pfad → (Info, Ort)."""
    index = {}
    for s in scan["global"]["settings"]:
        index[_norm(s["path"])] = (s, {"id": "global", "name": "Global", "path": scan["global"]["path"]})
    for p in scan["projects"]:
        for s in p["settings"]:
            index[_norm(s["path"])] = (s, {"id": p["path"], "name": p.get("relative") or p["name"],
                                           "path": p["path"]})
    return index


def _check_not_link(path: Path, stop: Path) -> None:
    """Weder die Datei noch ein Ordner bis zum Projekt-/Global-Ordner darf eine Verknüpfung sein."""
    current = path
    while True:
        if is_link(current):
            raise FixError(f"{current} ist eine Verknüpfung – wird aus Sicherheitsgründen nicht verändert")
        if _norm(current) == _norm(stop) or current.parent == current:
            return
        current = current.parent


def _load(info: dict, owner: dict) -> tuple[dict, bytes | None, str | None]:
    """Liest eine Settings-Datei frisch von der Platte (oder {} wenn sie fehlt)."""
    path = Path(info["path"])
    _check_not_link(path, Path(owner["path"]))
    if not path.exists():
        if info.get("exists"):
            raise FixError(f"{path} wurde seit dem Scan gelöscht – bitte neu scannen")
        return {}, None, None
    if not info.get("exists"):
        raise FixError(f"{path} ist seit dem Scan neu entstanden – bitte neu scannen")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise FixError(f"Datei nicht lesbar: {exc}") from None
    if sha256_bytes(raw) != info.get("sha256"):
        raise FixError(f"{path} hat sich seit dem Scan geändert – bitte neu scannen")
    text, _ = read_text(path)
    return parse_settings_text(text), raw, text


def _find_raw_hook(data: dict, event: str, group: int, index: int, sha: str):
    try:
        grp = data["hooks"][event][group]
        hook = grp["hooks"][index]
    except (KeyError, IndexError, TypeError):
        hook = grp = None
    if not isinstance(hook, dict) or hook_sha(event, grp.get("matcher"), hook) != sha:
        raise FixError("Der Hook wurde seit dem Scan verändert – bitte neu scannen")
    return grp, hook


def _same_matcher(a, b) -> bool:
    return (a if isinstance(a, str) else "") == (b if isinstance(b, str) else "")


def _has_hook(data: dict, event: str, matcher, hook: dict) -> bool:
    for grp in (data.get("hooks") or {}).get(event) or []:
        if isinstance(grp, dict) and _same_matcher(grp.get("matcher"), matcher):
            if any(h == hook for h in grp.get("hooks") or []):
                return True
    return False


def _add_hook(data: dict, event: str, src_group: dict, hook: dict) -> None:
    hooks = data.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise FixError("'hooks' in der Zieldatei ist kein Objekt – bitte zuerst von Hand prüfen")
    groups = hooks.setdefault(event, [])
    if not isinstance(groups, list):
        raise FixError(f"'hooks.{event}' in der Zieldatei ist keine Liste – bitte zuerst von Hand prüfen")
    for grp in groups:
        if isinstance(grp, dict) and isinstance(grp.get("hooks"), list) \
                and _same_matcher(grp.get("matcher"), src_group.get("matcher")):
            grp["hooks"].append(copy.deepcopy(hook))
            return
    new_group = {k: copy.deepcopy(v) for k, v in src_group.items() if k != "hooks"}
    new_group["hooks"] = [copy.deepcopy(hook)]
    groups.append(new_group)


def _remove_hook(data: dict, event: str, group: int, index: int) -> None:
    groups = data["hooks"][event]
    groups[group]["hooks"].pop(index)
    if not groups[group]["hooks"]:
        groups.pop(group)
    if not groups:
        del data["hooks"][event]
    if not data["hooks"]:
        del data["hooks"]


def _target_info(scan: dict, index: dict, target: dict) -> tuple[dict, dict]:
    """Zieldatei aus {id, scope} bestimmen – nur Dateien, die zum Scan gehören."""
    tid, scope = str(target.get("id", "")), str(target.get("scope", ""))
    if tid == "global":
        info = next((s for s in scan["global"]["settings"]), None)
        if info is None:
            raise FixError("Globale Settings-Datei unbekannt")
        return index[_norm(info["path"])]
    if scope not in TARGET_FILES:
        raise FixError("Ziel muss „Projekt“ oder „Lokal“ sein")
    project = next((p for p in scan["projects"] if _norm(p["path"]) == _norm(tid)), None)
    if project is None:
        raise FixError("Zielprojekt ist nicht Teil des Scans – bitte neu scannen")
    path = Path(project["path"]) / ".claude" / TARGET_FILES[scope]
    found = index.get(_norm(path))
    if found is None:
        raise FixError(f"Zieldatei unbekannt: {path}")
    return found


def find_hook(scan: dict, source: str, sha: str) -> tuple[dict, dict, dict]:
    """Hook im Scan suchen: (Settings-Info, Ort, Hook-Eintrag)."""
    index = settings_index(scan)
    found = index.get(_norm(source))
    if found is None:
        raise FixError("Quelldatei ist nicht Teil des Scans (Managed Settings werden nie verändert)")
    info, owner = found
    entry = next((h for h in info.get("hooks") or [] if h["sha"] == sha), None)
    if entry is None:
        raise FixError("Hook nicht gefunden – bitte neu scannen")
    return info, owner, entry


def preview_transfer(scan: dict, body: dict) -> dict:
    """Vorschau: welche Dateien wie verändert würden (nichts wird geschrieben)."""
    mode = body.get("mode")
    if mode not in MODES:
        raise FixError("Bitte „Kopieren“ oder „Verschieben“ wählen")
    targets = body.get("targets")
    if not isinstance(targets, list) or not targets or not all(isinstance(t, dict) for t in targets):
        raise FixError("Bitte mindestens ein Ziel wählen")

    index = settings_index(scan)
    src_info, src_owner, entry = find_hook(scan, str(body.get("source", "")), str(body.get("sha", "")))
    src_data, src_raw, src_text = _load(src_info, src_owner)
    if src_raw is None:
        raise FixError("Quelldatei fehlt – bitte neu scannen")
    src_group, raw_hook = _find_raw_hook(src_data, entry["event"], entry["group"], entry["index"], entry["sha"])

    files, skipped, seen = [], [], set()
    for target in targets:
        t_info, t_owner = _target_info(scan, index, target)
        key = _norm(t_info["path"])
        if key == _norm(src_info["path"]):
            raise FixError(f"{t_owner['name']} ({LAYER[t_info['scope']]}) ist die Quelldatei selbst")
        if key in seen:
            continue
        seen.add(key)
        data, raw, text = _load(t_info, t_owner)
        if _has_hook(data, entry["event"], src_group.get("matcher"), raw_hook):
            skipped.append({"name": t_owner["name"], "scope": t_info["scope"], "path": t_info["path"],
                            "reason": "Hook ist dort bereits vorhanden"})
            continue
        _add_hook(data, entry["event"], src_group, raw_hook)
        files.append(_file_change(t_info, t_owner, "target", raw, text, data))

    if not files and mode == "copy":
        raise FixError("Nichts zu tun: Der Hook ist in allen gewählten Zielen bereits vorhanden")

    if mode == "move":
        _remove_hook(src_data, entry["event"], entry["group"], entry["index"])
        files.append(_file_change(src_info, src_owner, "source", src_raw, src_text, src_data))

    return {
        "mode": mode,
        "verb": MODES[mode],
        "hook": {k: entry[k] for k in ("event", "matcher", "type", "command", "timeout", "description", "sha")},
        "source": {"path": src_info["path"], "scope": src_info["scope"], "name": src_owner["name"]},
        "files": files,
        "skipped": skipped,
        "shared": any(f["location"]["kind"] != "local" for f in files),
    }


def _file_change(info: dict, owner: dict, role: str, raw, text, data: dict) -> dict:
    after = dump_settings(data)
    # Anzeige nur maskiert: Geheimnisse aus Hook-Befehlen erscheinen nie im Diff
    show_before = dump_settings({k: mask_secrets(v, k) for k, v in parse_settings_text(text).items()}) \
        if text is not None else ""
    show_after = dump_settings({k: mask_secrets(v, k) for k, v in data.items()})
    return {
        "path": info["path"],
        "scope": info["scope"],
        "name": owner["name"],
        "role": role,
        "created": raw is None,
        "location": classify(info["path"]),
        "before_sha": sha256_bytes(raw) if raw is not None else None,
        "after_sha": sha256_text(after),
        "after": after,
        "diff": line_diff(show_before, show_after),
        "owner_path": owner["path"],
    }


def describe_transfer(proposal: dict) -> tuple[str, str]:
    """Bezeichnung und Beschreibung für das Änderungsprotokoll."""
    hook = proposal["hook"]
    targets = [f"{f['name']} ({LAYER.get(f['scope'], f['scope'])})"
               for f in proposal["files"] if f["role"] == "target"]
    src = proposal["source"]
    label = f"Hook {'verschoben' if proposal['mode'] == 'move' else 'kopiert'}: {hook['event']}"
    message = (f"{hook['description']['summary']} · von {src['name']} ({LAYER.get(src['scope'], src['scope'])})"
               + (f" nach {', '.join(targets)}" if targets else "")
               + (" – aus der Quelle entfernt" if proposal["mode"] == "move" else ""))
    return label, message


__all__ = ["MODES", "preview_transfer", "describe_transfer", "find_hook", "describe_hook"]
