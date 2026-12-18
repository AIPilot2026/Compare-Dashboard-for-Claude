"""Gesamtscan: globale Konfiguration, Managed Settings und alle Projekte."""

import json
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .analysis import analyze
from .config import GLOBAL_DIR, MANAGED_SETTINGS, PROJECT_ROOTS
from .discovery import find_projects
from .fileinfo import atomic_write_bytes
from .locations import ROOT_SCAN_TIMEOUT, LocationTimeout, classify, run_with_timeout
from .markdown import GLOBAL_PATTERNS, PROJECT_PATTERNS, collect_markdown
from .mcp import project_servers, read_user_config
from .misplaced import find_misplaced
from .settings import PERMISSION_LISTS, load_settings

SCHEMA_VERSION = 1


def scan_project(path: Path, root: Path, markers: list[str], local_mcp: dict) -> dict:
    try:
        relative = path.relative_to(root).as_posix() or "."
    except ValueError:
        relative = str(path)
    return {
        "name": path.name,
        "path": str(path),
        "relative": relative,
        "markers": markers,
        "settings": [
            load_settings(path / ".claude" / "settings.json", "project"),
            load_settings(path / ".claude" / "settings.local.json", "local"),
        ],
        "markdown": collect_markdown(path, PROJECT_PATTERNS, include_all=True),
        "mcp": project_servers(path, local_mcp),
        # Settings-Dateien, die Claude Code nicht liest (falscher Ort oder Name)
        "misplaced": find_misplaced(path),
    }


def settings_issues(where: str, settings: dict) -> list[dict]:
    issues = []
    if not settings.get("exists"):
        return issues
    path = settings["path"]
    parse = settings.get("parse", {})
    if not parse.get("ok", True):
        issues.append({"level": "error", "where": where, "path": path,
                       "message": parse.get("error")})
    perms = settings.get("permissions") or {}
    for msg in perms.get("issues", []):
        issues.append({"level": "error", "where": where, "path": path, "message": msg})
    for name in PERMISSION_LISTS:
        for rule in perms.get(name, []):
            if not rule["valid"]:
                msg = f"{name}: \"{rule['raw']}\" – {rule['issue']}"
                if rule.get("suggestion"):
                    msg += f" Vorschlag: \"{rule['suggestion']}\""
                issues.append({"level": "warning", "where": where, "path": path, "message": msg})
    return issues


def markdown_issues(where: str, files: list[dict]) -> list[dict]:
    return [{"level": "warning", "where": where, "path": f["path"], "message": f["error"]}
            for f in files if f.get("error")]


def collect_issues(result: dict) -> list[dict]:
    issues = []
    for s in result["managed"]["settings"]:
        issues += settings_issues("managed", s)
    for s in result["global"]["settings"]:
        issues += settings_issues("global", s)
    issues += markdown_issues("global", result["global"]["markdown"])
    for project in result["projects"]:
        for s in project["settings"]:
            issues += settings_issues(project["name"], s)
        issues += markdown_issues(project["name"], project["markdown"])
    return issues


def run_scan(global_dir: Path = GLOBAL_DIR, project_roots=PROJECT_ROOTS,
             managed_paths=MANAGED_SETTINGS) -> dict:
    global_dir = Path(global_dir)
    project_roots = [Path(r) for r in project_roots]
    root_status = []

    # Globaler Ordner – kann auf einem Netzlaufwerk liegen (servergespeichertes Profil)
    def scan_global():
        mcp_user, mcp_local = read_user_config(global_dir)
        return {
            "path": str(global_dir),
            "exists": global_dir.is_dir(),
            "settings": [load_settings(global_dir / "settings.json", "global")],
            "markdown": collect_markdown(global_dir, GLOBAL_PATTERNS),
            "mcp": mcp_user,
        }, mcp_local

    global_location = classify(global_dir)
    try:
        global_part, local_mcp = run_with_timeout(scan_global, ROOT_SCAN_TIMEOUT)
        global_status = {"ok": True}
    except (LocationTimeout, OSError) as exc:
        global_part = {"path": str(global_dir), "exists": False,
                       "settings": [{"scope": "global", "path": str(global_dir / "settings.json"),
                                     "exists": False}],
                       "markdown": [], "mcp": []}
        local_mcp = {}
        global_status = {"ok": False, "message": f"nicht erreichbar ({exc})"}
    global_part["location"] = global_location
    global_part["status"] = global_status

    # Jeden Projekt-Ordner mit Zeitlimit scannen: ein hängender Server
    # blockiert so nicht den ganzen Scan.
    projects = []
    for root in project_roots:
        location = classify(root)

        def scan_root(root=root):
            found = []
            for path, markers in find_projects([root]):
                found.append(scan_project(path, root, markers, local_mcp))
            return found

        try:
            if not root.is_dir():
                raise OSError("Ordner nicht gefunden")
            found = run_with_timeout(scan_root, ROOT_SCAN_TIMEOUT)
            for p in found:
                p["location"] = location
            projects += found
            root_status.append({"path": str(root), "ok": True, "projects": len(found), **location})
        except (LocationTimeout, OSError) as exc:
            root_status.append({"path": str(root), "ok": False, "projects": 0,
                                "message": f"nicht erreichbar – {exc}", **location})

    result = {
        "schema_version": SCHEMA_VERSION,
        "scanner_version": __version__,
        "scanned_at": datetime.now(timezone.utc).isoformat(),
        "sources": {
            "global_dir": str(global_dir),
            "project_roots": [str(r) for r in project_roots],
            "managed_candidates": [str(p) for p in managed_paths],
            "roots": root_status,
        },
        "managed": {
            "settings": [load_settings(Path(p), "managed")
                         for p in managed_paths if Path(p).is_file()],
        },
        "global": global_part,
        "projects": projects,
    }
    result["issues"] = collect_issues(result)
    result["analysis"] = analyze(result)
    return result


def write_scan(result: dict, out_path: Path) -> Path:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(out_path, json.dumps(result, indent=2, ensure_ascii=False).encode("utf-8"))
    return out_path
