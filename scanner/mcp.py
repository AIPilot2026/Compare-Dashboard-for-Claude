"""Phase 7: MCP-Server aus ~/.claude.json und .mcp.json einlesen.

- Global (User):  ~/.claude.json → "mcpServers"
- Lokal:          ~/.claude.json → "projects" → <Projektpfad> → "mcpServers"
- Projekt:        <Projekt>/.mcp.json → "mcpServers"

Aus ~/.claude.json werden nur die MCP-Einträge übernommen, nichts sonst.
Umgebungsvariablen, Header und geheime Argumente werden maskiert.
"""

import hashlib
import json
import os
import re
from pathlib import Path

from .fileinfo import read_text
from .settings import mask_secrets

SECRET_ARG_RE = re.compile(r"^(--?[\w-]*(key|token|secret|password)[\w-]*=)(.+)$", re.I)
SECRET_FLAG_RE = re.compile(r"--?[\w-]*(key|token|secret|password|passwd|auth)[\w-]*", re.I)


def norm(path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def load_json(path: Path):
    if not path.is_file():
        return None
    text, error = read_text(path)
    if error:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def mask_config(cfg: dict) -> dict:
    masked = mask_secrets(cfg)
    for key in ("env", "headers"):
        if isinstance(masked.get(key), dict):
            masked[key] = {k: "***" for k in masked[key]}
    if isinstance(masked.get("args"), list):
        args = [SECRET_ARG_RE.sub(r"\1***", a) if isinstance(a, str) else a for a in masked["args"]]
        # Wert als eigenes Argument: ["--token", "geheim"] → ["--token", "***"]
        for i in range(1, len(args)):
            prev = args[i - 1]
            if isinstance(prev, str) and SECRET_FLAG_RE.fullmatch(prev) and isinstance(args[i], str):
                args[i] = "***"
        masked["args"] = args
    return masked


def describe(name: str, cfg, layer: str, source: Path) -> dict:
    cfg = cfg if isinstance(cfg, dict) else {}
    masked = mask_config(cfg)
    if cfg.get("url"):
        target = str(masked.get("url", ""))
        kind = cfg.get("type") or "http"
    else:
        target = " ".join([str(masked.get("command", ""))] + [str(a) for a in masked.get("args", [])]).strip()
        kind = cfg.get("type") or "stdio"
    # Fingerabdruck über die echte Konfiguration – ohne sie zu speichern
    fp = hashlib.sha256(json.dumps(cfg, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    return {"name": name, "layer": layer, "type": kind, "target": target or "–",
            "source": str(source), "config": masked, "fingerprint": fp}


def servers(obj, layer: str, source: Path) -> list[dict]:
    block = (obj or {}).get("mcpServers")
    if not isinstance(block, dict):
        return []
    return [describe(name, cfg, layer, source) for name, cfg in sorted(block.items())]


def read_user_config(global_dir: Path) -> tuple[list[dict], dict]:
    """(globale Server, {normierter Projektpfad: lokale Server})"""
    path = Path(global_dir).parent / ".claude.json"
    data = load_json(path)
    if data is None:
        return [], {}
    local = {}
    projects = data.get("projects")
    if isinstance(projects, dict):
        for proj_path, proj in projects.items():
            if isinstance(proj, dict):
                found = servers(proj, "local", path)
                if found:
                    local[norm(proj_path)] = found
    return servers(data, "global", path), local


def project_servers(project: Path, local_map: dict) -> list[dict]:
    mcp_file = Path(project) / ".mcp.json"
    return servers(load_json(mcp_file), "project", mcp_file) + local_map.get(norm(project), [])
