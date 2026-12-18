"""Phase 2: Konflikt-Analyse der Rechte und Settings.

Für jedes Projekt werden alle Ebenen (Managed, Global, Projekt, Lokal)
zusammengeführt, die wirksamen Rechte berechnet und Auffälligkeiten
("Findings") erzeugt.

Auswertung wie in Claude Code: deny geht vor ask, ask geht vor allow –
unabhängig von der Ebene.

Hinweis: Der Abgleich von Mustern (welche Regel welche überdeckt) ist eine
Annäherung an das Verhalten von Claude Code, kein exakter Nachbau.
"""

import hashlib
import json
import re
from fnmatch import fnmatchcase

LAYERS = ("managed", "global", "project", "local")
LAYER_LABEL = {"managed": "Managed", "global": "Global", "project": "Projekt", "local": "Lokal"}
LISTS = ("allow", "ask", "deny")
STRENGTH = {"allow": 0, "ask": 1, "deny": 2}
LEVEL_ORDER = {"error": 0, "warning": 1, "info": 2}

# Werkzeug-Familien: Edit-Regeln gelten für alle Schreib-Werkzeuge,
# Read-Regeln für alle Lese-Werkzeuge.
FAMILY = {
    "edit": "edit", "write": "edit", "multiedit": "edit", "notebookedit": "edit",
    "read": "read", "glob": "read", "grep": "read",
}
PATH_FAMILIES = {"edit", "read"}

# Settings, deren Abweichung besonders wichtig ist
RISKY_SETTINGS = {
    "permissions.defaultMode", "permissions.additionalDirectories",
    "permissions.disableBypassPermissionsMode", "hooks",
    "enableAllProjectMcpServers", "enabledMcpjsonServers",
}

MISSING = object()

# --------------------------------------------------------------------------
# Risiko-Einstufung von allow-Regeln
# --------------------------------------------------------------------------
RISK_LABEL = {"high": "Hohes Risiko", "medium": "Erhöhtes Risiko"}
SHELL_TOOLS = {"bash", "powershell"}
ANY_SPECS = {"*", "**", "**/*", "/**", "./**"}
# Befehle, die löschen, Rechte ändern, Code nachladen oder nach außen senden können
RISKY_COMMANDS = {
    "rm", "rmdir", "del", "erase", "rd", "format", "dd", "mkfs", "shutdown",
    "sudo", "su", "runas", "chmod", "chown", "icacls", "reg",
    "curl", "wget", "ssh", "scp", "ftp", "nc",
    "bash", "sh", "cmd", "powershell", "pwsh", "eval",
    "remove-item", "invoke-expression", "iex", "invoke-webrequest", "iwr", "start-process",
    "docker", "kubectl",
}
RISKY_PREFIXES = ("git push", "git reset --hard", "git clean", "npm publish", "pip install", "npm install -g")


def rule_risk(tool: str, spec) -> dict | None:
    """Stuft eine allow-Regel ein: {"level": "high"|"medium", "reason": …} oder None."""
    t = tool.lower()
    s = (spec or "").strip()
    if t in SHELL_TOOLS:
        if spec is None or s in ANY_SPECS:
            return {"level": "high", "reason": "erlaubt jeden Befehl ohne Rückfrage"}
        low = s.lower()
        first = low.split()[0].rstrip("*:") if low.split() else ""
        if first in RISKY_COMMANDS or low.startswith(RISKY_PREFIXES):
            return {"level": "medium",
                    "reason": "erlaubt Befehle, die löschen, Rechte ändern, Software nachladen "
                              "oder Daten nach außen senden können"}
        return None
    if family(t) == "edit":
        # "//pfad" = absoluter Pfad, "~/pfad" = Benutzerordner, "C:…" = Laufwerk
        if s.startswith(("//", "~")) or (len(s) > 1 and s[1] == ":"):
            return {"level": "high", "reason": "erlaubt Änderungen außerhalb des Projektordners"}
        if spec is None or s in ANY_SPECS:
            return {"level": "medium",
                    "reason": "erlaubt Änderungen an jeder Datei, auch an .env oder Schlüsseldateien"}
        return None
    if t == "webfetch" and (spec is None or s in ANY_SPECS):
        return {"level": "medium", "reason": "erlaubt Abrufe von jeder Internetadresse"}
    return None


# --------------------------------------------------------------------------
# Muster
# --------------------------------------------------------------------------

def family(tool: str) -> str:
    return FAMILY.get(tool.lower(), tool.lower())


def normalize_spec(tool: str, spec):
    if spec is None:
        return None
    s = spec.strip()
    if tool.lower() == "bash" and s.endswith(":*"):
        s = s[:-2] + " *"          # alte Schreibweise "git:*"
    if family(tool) in PATH_FAMILIES and s.startswith("./"):
        s = s[2:]
    return s


def make_key(tool: str, spec) -> str:
    return tool if spec is None else f"{tool}({spec})"


def _anchor(path_pattern: str) -> str:
    # Wie bei .gitignore: ein Muster ohne "/" gilt in jedem Unterordner
    return path_pattern if "/" in path_pattern else "**/" + path_pattern


def glob_to_regex(pattern: str) -> re.Pattern:
    out, i, n = [], 0, len(pattern)
    while i < n:
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out), re.S)


def spec_covers(fam: str, a, b) -> bool:
    """Deckt Muster a alles ab, was Muster b abdeckt?"""
    if a is None:
        return True
    if b is None:
        return False
    if a == b:
        return True
    if fam in PATH_FAMILIES:
        return glob_to_regex(_anchor(a)).fullmatch(_anchor(b)) is not None
    return fnmatchcase(b, a)


def covers(a: dict, b: dict) -> bool:
    return family(a["tool"]) == family(b["tool"]) and spec_covers(family(a["tool"]), a["spec"], b["spec"])


# --------------------------------------------------------------------------
# Hilfen
# --------------------------------------------------------------------------

def where(e: dict) -> str:
    return f"{LAYER_LABEL[e['layer']]}: {e['list']}"


def short(value) -> str:
    if value is MISSING:
        return "nicht gesetzt"
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= 80 else text[:77] + "..."


def layer_files(scan: dict, project: dict | None = None) -> list[tuple[str, dict]]:
    files = [("managed", s) for s in scan["managed"]["settings"]]
    files += [("global", s) for s in scan["global"]["settings"]]
    if project:
        files += [(s["scope"], s) for s in project["settings"]]
    return [(layer, s) for layer, s in files if s.get("exists")]


def collect_entries(files):
    entries, invalid = [], []
    for layer, s in files:
        perms = s.get("permissions") or {}
        for lst in LISTS:
            for rule in perms.get(lst, []):
                e = {"layer": layer, "list": lst, "raw": rule["raw"], "path": s["path"], "rule": rule}
                if rule["valid"]:
                    e["tool"] = rule["tool"]
                    e["spec"] = normalize_spec(rule["tool"], rule["specifier"])
                    e["key"] = make_key(e["tool"], e["spec"])
                    entries.append(e)
                else:
                    invalid.append(e)
    return entries, invalid


def flatten_settings(s: dict) -> dict:
    out = dict(s.get("settings") or {})
    for k, v in ((s.get("permissions") or {}).get("other") or {}).items():
        out[f"permissions.{k}"] = v
    return out


class FindingFactory:
    def __init__(self, scope: str):
        self.scope = scope
        self.items = []

    def add(self, type_, level, title, message, involved, key=None, suggestion=None, fix=None):
        signature = json.dumps(
            [self.scope, type_, key,
             sorted((e["layer"], e["list"], str(e["raw"])) for e in involved)],
            ensure_ascii=False)
        fp = hashlib.sha256(signature.encode("utf-8")).hexdigest()
        self.items.append({
            "id": fp[:12],
            "fingerprint": fp,
            "type": type_,
            "level": level,
            "title": title,
            "message": message,
            "rule_key": key,
            "layers": sorted({e["layer"] for e in involved}, key=LAYERS.index),
            "involved": [{"layer": e["layer"], "list": e["list"], "raw": e["raw"], "path": e["path"]}
                         for e in involved],
            "suggestion": suggestion,
            # Maschinenlesbarer Korrekturvorschlag (Phase 6) oder None
            "fix": fix,
        })


def remove_ops(entries) -> list[dict]:
    return [{"action": "remove", "path": e["path"], "list": e["list"], "raw": e["raw"]}
            for e in entries]


# --------------------------------------------------------------------------
# Analyse
# --------------------------------------------------------------------------

def analyze_layers(files, scope: str, mcp: list | None = None) -> dict:
    f = FindingFactory(scope)
    entries, invalid = collect_entries(files)
    # Korrekturen dürfen nur Dateien der eigenen Ebene ändern – nie Managed.
    writable = {"global"} if scope == "global" else {"project", "local"}

    # 5) Syntax: ungültige Dateien und Regeln
    for layer, s in files:
        parse = s.get("parse") or {}
        if not parse.get("ok", True):
            fix = None
            if parse.get("jsonc_fallback") and layer in writable:
                fix = {"label": "Als gültiges JSON speichern (Kommentare entfallen)",
                       "ops": [{"action": "rewrite", "path": s["path"]}]}
            f.add("syntax", "error", "Datei ist kein gültiges JSON", parse.get("error"),
                  [{"layer": layer, "list": "datei", "raw": s["path"], "path": s["path"]}], fix=fix)
    for e in invalid:
        sug = e["rule"].get("suggestion")
        fix = None
        if sug and e["layer"] in writable:
            fix = {"label": f"Regel zu „{sug}“ korrigieren",
                   "ops": [{"action": "replace", "path": e["path"], "list": e["list"],
                            "raw": e["raw"], "new": sug}]}
        f.add("syntax", "warning", "Ungültige Regel",
              f"„{e['raw']}“ in {where(e)} wird von Claude Code vermutlich nicht erkannt "
              "und ist damit wirkungslos.",
              [e], suggestion=f"Ersetzen durch „{sug}“" if sug else None, fix=fix)

    rows = {}
    for e in entries:
        rows.setdefault(e["key"], []).append(e)

    table = []
    for key, row in rows.items():
        rep = row[0]
        direct = {e["list"] for e in row}
        others = [o for o in entries if o["key"] != key]

        # Regeln anderer Zeilen, die diese Regel überdecken
        covering = [o for o in others if covers(o, rep)]
        strongest = max([STRENGTH[l] for l in direct] + [STRENGTH[o["list"]] for o in covering])
        effective = LISTS[strongest]
        decisive = [o for o in covering if STRENGTH[o["list"]] == strongest
                    and STRENGTH[o["list"]] > max(STRENGTH[l] for l in direct)]

        cells = {layer: sorted({e["list"] for e in row if e["layer"] == layer}, key=STRENGTH.get)
                 for layer in LAYERS}

        # Risiko: weit gefasste allow-Regeln kennzeichnen. Ein Befund entsteht nur,
        # wenn die Regel wirklich wirkt und in der eigenen Ebene steht.
        risk = rule_risk(rep["tool"], rep["spec"]) if "allow" in direct else None
        if risk:
            for e in row:
                if e["list"] == "allow":
                    e["rule"]["risk"] = risk          # für die Anzeige in der Oberfläche
            own = [e for e in row if e["list"] == "allow" and e["layer"] in writable]
            if own and effective == "allow":
                f.add("risk", "warning" if risk["level"] == "high" else "info", RISK_LABEL[risk["level"]],
                      f"allow „{key}“ ({', '.join(LAYER_LABEL[e['layer']] for e in own)}) {risk['reason']}.",
                      own, key=key,
                      suggestion="Enger fassen (z. B. nur bestimmte Befehle oder Ordner) oder nach „ask“ verschieben")

        table.append({
            "risk": risk["level"] if risk and effective == "allow" else None,
            "key": key,
            "tool": rep["tool"],
            "specifier": rep["spec"],
            "cells": {k: v for k, v in cells.items() if v},
            "effective": effective,
            "restricted_by": [{"key": o["key"], "layer": o["layer"], "list": o["list"]}
                              for o in decisive],
        })

        # 1) Widerspruch: gleiche Regel in verschiedenen Listen
        contradiction = len(direct) > 1
        if contradiction:
            level = "error" if {"allow", "deny"} <= direct else "warning"
            places = ", ".join(f"{LAYER_LABEL[e['layer']]} als {e['list']}" for e in row)
            weaker = [e for e in row if e["list"] != max(direct, key=STRENGTH.get)]
            removable = [e for e in weaker if e["layer"] in writable]
            fix = None
            if removable:
                fix = {"label": "Wirkungslose Einträge entfernen: "
                                + ", ".join(where(e) for e in removable),
                       "ops": remove_ops(removable)}
            f.add("contradiction", level, "Widerspruch",
                  f"„{key}“ steht in {places} – wirksam ist {effective}.",
                  row, key=key,
                  suggestion="Wirkungslose Einträge entfernen: "
                             + ", ".join(f"{where(e)}" for e in weaker),
                  fix=fix)

        # 2) Wirkungslose Regel: durch breitere, strengere Regel überdeckt
        shadowed = False
        if not contradiction and decisive:
            shadowed = True
            blockers = ", ".join(f"„{o['key']}“ ({where(o)})" for o in decisive)
            removable = [e for e in row if e["layer"] in writable]
            fix = None
            if removable:
                fix = {"label": f"Wirkungslose Regel „{key}“ entfernen", "ops": remove_ops(removable)}
            f.add("shadowed", "warning", "Wirkungslose Regel",
                  f"{rep['list']} für „{key}“ ({LAYER_LABEL[rep['layer']]}) greift nicht – "
                  f"{blockers} geht vor, wirksam ist {effective}.",
                  row + decisive, key=key,
                  suggestion=f"Eintrag „{key}“ entfernen oder {blockers} anpassen",
                  fix=fix)

        # 3) Überlappung: breites allow wird durch engere ask/deny eingeschränkt
        for e in row:
            if e["list"] != "allow":
                continue
            restrictors = [o for o in others if o["list"] in ("ask", "deny") and covers(e, o)]
            if restrictors and any(o["layer"] != e["layer"] for o in restrictors):
                names = ", ".join(f"„{o['key']}“ ({where(o)})" for o in restrictors)
                f.add("overlap", "info", "Überlappung",
                      f"allow „{key}“ ({LAYER_LABEL[e['layer']]}) wird eingeschränkt durch {names}.",
                      [e] + restrictors, key=key)

        # 4) Unterschied zu Global: Regel nur in Projekt/Lokal
        project_entries = [e for e in row if e["layer"] in ("project", "local")]
        base_entries = [e for e in row if e["layer"] in ("managed", "global")]
        if project_entries and not base_entries and not contradiction and not shadowed:
            lst = project_entries[0]["list"]
            kind = "Erweiterung" if lst == "allow" else "Einschränkung"
            f.add("difference", "info", kind,
                  f"„{key}“ ist nur in {', '.join(where(e) for e in project_entries)} "
                  f"eingetragen, nicht global.",
                  project_entries, key=key)

    # 5b) Riskante Einstellungen der eigenen Ebene
    for layer, s in files:
        if layer not in writable:
            continue
        flat = flatten_settings(s)
        entry = lambda text: [{"layer": layer, "list": "setting", "raw": text, "path": s["path"]}]  # noqa: E731
        if flat.get("permissions.defaultMode") == "bypassPermissions":
            f.add("risk", "warning", RISK_LABEL["high"],
                  f"Modus „bypassPermissions“ ({LAYER_LABEL[layer]}): Claude fragt bei nichts mehr nach.",
                  entry("permissions.defaultMode = bypassPermissions"), key="permissions.defaultMode",
                  suggestion="Nur in abgeschotteten Umgebungen verwenden")
        if flat.get("enableAllProjectMcpServers") is True:
            f.add("risk", "info", RISK_LABEL["medium"],
                  f"„enableAllProjectMcpServers“ ({LAYER_LABEL[layer]}): MCP-Server aus .mcp.json "
                  "werden ohne Rückfrage gestartet.",
                  entry("enableAllProjectMcpServers = true"), key="enableAllProjectMcpServers",
                  suggestion="Server einzeln über „enabledMcpjsonServers“ freigeben")

    # 6) Andere Settings: Abweichungen von Global
    reference = {}
    for layer, s in files:
        if layer == "global":
            reference.update(flatten_settings(s))
    for layer, s in files:
        if layer == "managed":
            reference.update(flatten_settings(s))     # Managed hat Vorrang
    for layer, s in files:
        if layer not in ("project", "local"):
            continue
        for k, v in flatten_settings(s).items():
            ref = reference.get(k, MISSING)
            if ref == v:
                continue
            if k == "permissions.defaultMode" and v == "bypassPermissions":
                level = "error"
            elif k in RISKY_SETTINGS:
                level = "warning"
            else:
                level = "info"
            f.add("setting", level, "Abweichende Einstellung",
                  f"„{k}“ ist in {LAYER_LABEL[layer]} {short(v)}, global {short(ref)}.",
                  # (z. B. „model“ ist in Lokal "opus", global nicht gesetzt.)
                  [{"layer": layer, "list": "setting", "raw": f"{k} = {short(v)}", "path": s["path"]}],
                  key=k)

    # 7) MCP-Server: zusätzliche oder abweichend konfigurierte Server
    mcp = mcp or []
    base_servers = {s["name"]: s for s in mcp if s["layer"] in ("managed", "global")}
    for s in mcp:
        if s["layer"] not in ("project", "local"):
            continue
        entry = {"layer": s["layer"], "list": "mcp", "raw": f"{s['name']}: {s['target']}",
                 "path": s["source"]}
        base = base_servers.get(s["name"])
        if base is None:
            f.add("mcp", "info", "Zusätzlicher MCP-Server",
                  f"MCP-Server „{s['name']}“ ({s['target']}) ist nur in "
                  f"{LAYER_LABEL[s['layer']]} eingetragen.", [entry], key=f"mcp:{s['name']}")
        elif base["fingerprint"] != s["fingerprint"]:
            base_entry = {"layer": base["layer"], "list": "mcp",
                          "raw": f"{base['name']}: {base['target']}", "path": base["source"]}
            f.add("mcp", "warning", "MCP-Server abweichend konfiguriert",
                  f"„{s['name']}“ ist in {LAYER_LABEL[s['layer']]} anders konfiguriert als global "
                  f"({s['target']} statt {base['target']}). Die Projekt-Einstellung hat Vorrang.",
                  [entry, base_entry], key=f"mcp:{s['name']}")

    findings = sorted(f.items, key=lambda x: (LEVEL_ORDER[x["level"]], x["rule_key"] or ""))
    table.sort(key=lambda r: (r["tool"].lower(), r["specifier"] or ""))
    return {"rows": table, "findings": findings}


def status_of(findings) -> str:
    levels = {x["level"] for x in findings}
    if levels & {"error", "warning"}:
        return "conflict"
    if levels:
        return "differences"
    return "clean"


def summarize(findings) -> dict:
    counts = {"error": 0, "warning": 0, "info": 0}
    for x in findings:
        counts[x["level"]] += 1
    return counts


def misplaced_findings(project: dict) -> list[dict]:
    """Befunde für Settings-Dateien, die Claude Code nicht liest (siehe misplaced.py)."""
    from .misplaced import describe
    f = FindingFactory(project["path"])
    for m in project.get("misplaced", []):
        level, title, message, suggestion = describe(m)
        f.add("misplaced", level, title, message,
              [{"layer": "project", "list": "datei", "raw": m["relative"], "path": m["path"]}],
              key=f"datei:{m['relative']}", suggestion=suggestion)
    return f.items


def analyze(scan: dict) -> dict:
    global_mcp = scan["global"].get("mcp", [])
    global_result = analyze_layers(layer_files(scan), "global", global_mcp)
    result = {
        "global": {**global_result,
                   "status": status_of(global_result["findings"]),
                   "counts": summarize(global_result["findings"])},
        "projects": {},
    }
    for project in scan["projects"]:
        r = analyze_layers(layer_files(scan, project), project["path"],
                           global_mcp + project.get("mcp", []))
        # Nur Findings, an denen Projekt oder Lokal beteiligt sind –
        # rein globale Befunde stehen unter "global".
        own = [x for x in r["findings"] if set(x["layers"]) & {"project", "local"}]
        own += misplaced_findings(project)
        result["projects"][project["path"]] = {
            "rows": r["rows"],
            "findings": own,
            "status": status_of(own),
            "counts": summarize(own),
        }
    return result
