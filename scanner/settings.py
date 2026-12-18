"""Einlesen von settings.json-Dateien und Zerlegen der Permission-Regeln."""

import json
import re
from pathlib import Path

from .fileinfo import file_meta, read_text

PERMISSION_LISTS = ("allow", "ask", "deny")

# Werkzeug oder Werkzeug(Muster), z. B. "Edit", "Bash(git *)", "mcp__server__tool"
RULE_RE = re.compile(r"^(?P<tool>[A-Za-z_][\w\-]*)(?:\((?P<spec>.*)\))?$", re.S)

# Schlüssel, deren Werte nicht im Klartext in scan.json landen sollen
SECRET_KEY_RE = re.compile(r"(key|token|secret|password|passwd|credential)", re.I)

# Geheimnisse INNERHALB von Texten (Hook-Befehle, URLs, Argumente) – unabhängig
# davon, wie das Feld heißt. Reihenfolge: bekannte Formate zuerst.
SECRET_TEXT_PATTERNS = [
    # bekannte Schlüsselformate (Anthropic, OpenAI, GitHub, Slack, AWS, Google)
    (re.compile(r"\b(?:sk-ant-[A-Za-z0-9_-]{16,}|sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}"
                r"|github_pat_[A-Za-z0-9_]{20,}|xox[abprs]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}"
                r"|AIza[0-9A-Za-z_-]{30,})"), "***"),
    # Authorization: Bearer … / Basic … / Token …
    (re.compile(r"(?i)\b(bearer|basic|token)(\s+)[A-Za-z0-9._~+/=-]{8,}"), r"\1\2***"),
    # Zugangsdaten in URLs: https://nutzer:passwort@host
    (re.compile(r"(?i)\b(https?://)[^/\s:@]+:[^/\s@]+@"), r"\1***@"),
    # key=wert in URLs und Argumenten: ?api_key=…, &token=…, --password=…
    (re.compile(r"(?i)((?:^|[?&;\s-])(?:api[_-]?key|apikey|access[_-]?token|auth[_-]?token|token|secret"
                r"|client[_-]?secret|password|passwd|pwd|key)=)[^&\s'\"]+"), r"\1***"),
    # --token wert / --api-key wert
    (re.compile(r"(?i)(--(?:api[_-]?key|token|secret|password|auth)\s+)(?!\*\*\*)[^\s'\"]+"), r"\1***"),
]


def mask_text(text: str) -> str:
    """Ersetzt erkennbare Geheimnisse innerhalb eines Textes durch ***."""
    for pattern, repl in SECRET_TEXT_PATTERNS:
        text = pattern.sub(repl, text)
    return text


def parse_rule(raw) -> dict:
    """Zerlegt eine Regel wie "Edit(src/**)" in Werkzeug und Muster."""
    if not isinstance(raw, str):
        return {"raw": raw, "tool": None, "specifier": None, "valid": False,
                "issue": "Regel ist kein Text", "suggestion": None}

    text = raw.strip()
    match = RULE_RE.match(text)
    if match:
        return {"raw": raw, "tool": match["tool"], "specifier": match["spec"],
                "valid": True, "issue": None, "suggestion": None}

    # Häufiger Fehler: "Edit src/**" statt "Edit(src/**)"
    suggestion = None
    parts = text.split(None, 1)
    if len(parts) == 2 and RULE_RE.match(parts[0]) and "(" not in parts[0]:
        suggestion = f"{parts[0]}({parts[1]})"
    return {"raw": raw, "tool": None, "specifier": None, "valid": False,
            "issue": "Ungültiges Format – erwartet Werkzeug(Muster), z. B. Edit(src/**)",
            "suggestion": suggestion}


def strip_jsonc(text: str) -> str:
    """Entfernt //- und /* */-Kommentare sowie nachgestellte Kommas.

    Wird nur als Rettungsversuch genutzt, damit das Dashboard eine
    fehlerhafte Datei trotzdem anzeigen kann.
    """
    out = []
    i, n = 0, len(text)
    in_string = False
    while i < n:
        c = text[i]
        if in_string:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if c == '"':
                in_string = False
            i += 1
            continue
        if c == '"':
            in_string = True
            out.append(c)
            i += 1
        elif text.startswith("//", i):
            end = text.find("\n", i)
            i = n if end == -1 else end
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end == -1 else end + 2
        else:
            out.append(c)
            i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def mask_secrets(value, key: str = ""):
    """Ersetzt geheime Werte durch '***' (rekursiv)."""
    if key == "env" and isinstance(value, dict):
        return {k: "***" for k in value}
    if isinstance(value, dict):
        return {k: mask_secrets(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [mask_secrets(v) for v in value]
    if key and SECRET_KEY_RE.search(key) and isinstance(value, str):
        return "***"
    if isinstance(value, str):
        return mask_text(value)
    return value


def extract_permissions(perms) -> dict:
    result = {"allow": [], "ask": [], "deny": [], "other": {}, "issues": []}
    if perms is None:
        return result
    if not isinstance(perms, dict):
        result["issues"].append("'permissions' ist kein Objekt")
        return result

    for name in PERMISSION_LISTS:
        rules = perms.get(name, [])
        if not isinstance(rules, list):
            result["issues"].append(f"'permissions.{name}' ist keine Liste")
            continue
        result[name] = [parse_rule(r) for r in rules]

    result["other"] = {k: v for k, v in perms.items() if k not in PERMISSION_LISTS}
    return result


def load_settings(path: Path, scope: str) -> dict:
    """Liest eine Settings-Datei.

    scope: "managed", "global", "project" oder "local".
    """
    info = {"scope": scope, "path": str(path), "exists": path.is_file()}
    if not info["exists"]:
        return info

    info.update(file_meta(path))
    text, error = read_text(path)
    if error:
        info["parse"] = {"ok": False, "error": error, "jsonc_fallback": False}
        return info

    parse = {"ok": True, "error": None, "jsonc_fallback": False}
    data = None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        parse["ok"] = False
        parse["error"] = f"Ungültiges JSON (Zeile {exc.lineno}, Spalte {exc.colno}): {exc.msg}"
        try:
            data = json.loads(strip_jsonc(text))
            parse["jsonc_fallback"] = True
            parse["error"] += (" – die Datei enthält vermutlich Kommentare oder nachgestellte"
                               " Kommas. Claude Code kann sie so möglicherweise nicht lesen.")
        except json.JSONDecodeError:
            pass

    if data is not None and not isinstance(data, dict):
        parse["ok"] = False
        parse["error"] = "Oberste Ebene ist kein JSON-Objekt"
        data = None

    info["parse"] = parse
    if data is None:
        return info

    info["permissions"] = extract_permissions(data.get("permissions"))
    from .hooks import extract_hooks   # spät importiert: hooks.py nutzt mask_secrets von hier
    info["hooks"], info["hook_issues"] = extract_hooks(data.get("hooks"))
    info["settings"] = {k: mask_secrets(v, k) for k, v in data.items() if k != "permissions"}
    return info
