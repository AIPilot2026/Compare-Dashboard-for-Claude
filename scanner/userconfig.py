"""Frei wählbare Ablageorte (Ersteinrichtung und spätere Änderung).

Gespeichert in data\\konfiguration.json – nur auf diesem Rechner:

    {
      "version": 1,
      "project_roots": ["C:\\Users\\…\\Projekte", "\\\\fileserver\\Projekte"],
      "global_dir": "C:\\Users\\…\\.claude",
      "trusted_servers": ["fileserver"]
    }

Ordner auf einem Server werden nur verwendet, wenn der Server in
"trusted_servers" steht – das bestätigt der User ausdrücklich in der Oberfläche.

Fehlt die Datei, gilt das Dashboard als „noch nicht eingerichtet“.
"""

import json
import os
from pathlib import Path

from .config import GLOBAL_DIR, PROJECT_ROOTS, SKIP_DIRS
from .fileinfo import atomic_write_bytes
from .locations import CHECK_TIMEOUT, LocationTimeout, classify, is_link, run_with_timeout

CONFIG_VERSION = 1


class ConfigError(Exception):
    """Ungültige Eingabe – Text wird dem User angezeigt."""


def default_config() -> dict:
    """Vorschlag für die Ersteinrichtung."""
    roots, seen = [], set()
    for p in PROJECT_ROOTS:
        if not Path(p).is_dir():
            continue
        key = os.path.normcase(str(Path(p).resolve()))       # „projects“ = „Projects“ unter Windows/macOS
        if key in seen or any(key.startswith(s + os.sep) or s.startswith(key + os.sep) for s in seen):
            continue
        seen.add(key)
        roots.append(str(p))
    return {"project_roots": roots, "global_dir": str(GLOBAL_DIR)}


def normalize_path(raw) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise ConfigError("Leerer Pfad")
    text = os.path.expandvars(os.path.expanduser(raw.strip().strip('"')))
    path = Path(text)
    if not path.is_absolute():
        raise ConfigError(f"Bitte einen vollständigen Pfad angeben (z. B. C:\\Users\\…): {raw}")
    return os.path.normpath(str(path))


def check_folder(raw, trusted_servers=()) -> dict:
    """Prüft einen Ordner und liefert eine kleine Vorschau für die Oberfläche.

    Ordner auf einem Server werden erst angefasst, wenn der Server als
    vertrauenswürdig bestätigt ist – schon der bloße Zugriff auf \\\\server
    sendet Windows-Anmeldeinformationen an diesen Server.
    """
    try:
        path = normalize_path(raw)
    except ConfigError as exc:
        return {"ok": False, "path": raw, "message": str(exc)}
    location = classify(path)
    base = {"path": path, "location": location}
    server = location.get("server")
    if location["kind"] == "network" and server and server not in {s.lower() for s in trusted_servers}:
        return {**base, "ok": False, "needs_trust": True,
                "message": f"Server „{server}“ ist noch nicht als vertrauenswürdig bestätigt"}
    try:
        return {**base, **run_with_timeout(_inspect_folder, CHECK_TIMEOUT, path)}
    except LocationTimeout as exc:
        return {**base, "ok": False, "message": f"Server antwortet nicht ({exc})"}


def _inspect_folder(path: str) -> dict:
    p = Path(path)
    if not p.exists():
        return {"ok": False, "message": "Ordner nicht gefunden (oder kein Zugriff)"}
    if not p.is_dir():
        return {"ok": False, "message": "Das ist eine Datei, kein Ordner"}
    if is_link(p):
        return {"ok": False, "message": "Verknüpfung (Symlink/Junction) – bitte den echten Ordner wählen"}
    try:
        subdirs = sorted(e.name for e in os.scandir(p)
                         if e.is_dir(follow_symlinks=False) and not e.name.startswith(".")
                         and e.name.lower() not in SKIP_DIRS)
    except OSError as exc:
        return {"ok": False, "message": f"Kein Zugriff: {exc}"}
    return {
        "ok": True,
        "subfolders": len(subdirs),
        "sample": subdirs[:8],
        "has_settings": (p / "settings.json").is_file(),
    }


def validate(data: dict) -> dict:
    """Prüft eine Eingabe und liefert die bereinigte Konfiguration."""
    if not isinstance(data, dict):
        raise ConfigError("Ungültige Eingabe")
    roots_in = data.get("project_roots")
    if not isinstance(roots_in, list) or not roots_in:
        raise ConfigError("Bitte mindestens einen Projekt-Ordner angeben")
    trusted_in = data.get("trusted_servers") or []
    if not isinstance(trusted_in, list) or not all(isinstance(s, str) for s in trusted_in):
        raise ConfigError("Ungültige Liste vertrauenswürdiger Server")
    trusted = {s.strip().lower() for s in trusted_in if s.strip()}

    roots, seen = [], set()
    for raw in roots_in:
        if isinstance(raw, str) and not raw.strip():
            continue                                   # leere Zeilen ignorieren
        check = check_folder(raw, trusted)
        if not check["ok"]:
            raise ConfigError(f"Projekt-Ordner „{check['path']}“: {check['message']}")
        key = os.path.normcase(check["path"])
        if key not in seen:
            seen.add(key)
            roots.append(check["path"])
    if not roots:
        raise ConfigError("Bitte mindestens einen Projekt-Ordner angeben")

    # Ein Ordner innerhalb eines anderen würde Projekte doppelt zählen
    for a in roots:
        for b in roots:
            if a != b and os.path.normcase(a).startswith(os.path.normcase(b).rstrip("\\/") + os.sep):
                raise ConfigError(f"„{a}“ liegt bereits in „{b}“ – bitte nur einen der beiden angeben")

    global_raw = data.get("global_dir") or str(GLOBAL_DIR)
    g = check_folder(global_raw, trusted)
    if not g["ok"]:
        raise ConfigError(f"Globaler Claude-Ordner „{g['path']}“: {g['message']}")

    # Nur Server speichern, die tatsächlich verwendet werden
    used = {classify(p).get("server") for p in [*roots, g["path"]]}
    return {"version": CONFIG_VERSION, "project_roots": roots, "global_dir": g["path"],
            "trusted_servers": sorted(s for s in trusted if s in used)}


class ConfigStore:
    def __init__(self, path: Path):
        self.path = Path(path)

    def load(self) -> dict | None:
        """Gespeicherte Konfiguration oder None (noch nicht eingerichtet)."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(data, dict) or not isinstance(data.get("project_roots"), list):
            return None
        trusted = data.get("trusted_servers") or []
        return {"version": data.get("version", CONFIG_VERSION),
                "project_roots": [str(r) for r in data["project_roots"]],
                "global_dir": str(data.get("global_dir") or GLOBAL_DIR),
                "trusted_servers": [str(s).lower() for s in trusted if isinstance(s, str)]}

    def effective(self) -> dict:
        """Gespeicherte Konfiguration – oder der Vorschlag, solange nichts gespeichert ist."""
        return self.load() or {"version": CONFIG_VERSION, "trusted_servers": [], **default_config()}

    def allowed_roots(self) -> tuple[list[str], str]:
        """Ordner, die gescannt werden dürfen: Netzwerk-Ordner nur bei bestätigtem Server.

        Schutz gegen eine von außen manipulierte Konfigurationsdatei.
        """
        cfg = self.effective()
        trusted = set(cfg.get("trusted_servers", []))

        def ok(p):
            loc = classify(p)
            return loc["kind"] != "network" or (loc.get("server") or "") in trusted

        roots = [r for r in cfg["project_roots"] if ok(r)]
        global_dir = cfg["global_dir"] if ok(cfg["global_dir"]) else str(GLOBAL_DIR)
        return roots, global_dir

    def save(self, data: dict) -> dict:
        cfg = validate(data)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(self.path, json.dumps(cfg, indent=2, ensure_ascii=False).encode("utf-8"))
        return cfg
