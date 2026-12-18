"""Hooks aus Settings-Dateien auflisten und in Klartext beschreiben.

Ein Hook steht in einer Settings-Datei unter
    "hooks": { "<Ereignis>": [ { "matcher": "...", "hooks": [ {Hook}, ... ] }, ... ] }

Für jeden einzelnen Hook entsteht ein Eintrag mit
  - Position (Ereignis, Gruppe, Index) – damit er sich später wiederfinden lässt,
  - Prüfsumme des *unmaskierten* Inhalts (``sha``) – damit Kopieren/Verschieben
    nur genau den Hook anfasst, den der User gesehen hat,
  - Kurzbeschreibung auf Deutsch (wann · wobei · was).

Die Beschreibung ist eine Annäherung anhand typischer Befehle; der vollständige
(maskierte) Befehl wird immer mit angezeigt.
"""

import hashlib
import hmac
import json
import re
import secrets

from .settings import mask_secrets

# --- Ereignisse ------------------------------------------------------------------
# Wann Claude Code das Ereignis auslöst (Klartext) und ob ein Matcher Werkzeuge meint.
EVENTS = {
    "PreToolUse": ("bevor Claude ein Werkzeug benutzt", "tool"),
    "PostToolUse": ("nachdem Claude ein Werkzeug erfolgreich benutzt hat", "tool"),
    "PostToolUseFailure": ("nachdem ein Werkzeug fehlgeschlagen ist", "tool"),
    "PermissionRequest": ("wenn Claude um Erlaubnis fragt", "tool"),
    "UserPromptSubmit": ("wenn du eine Nachricht abschickst", None),
    "Notification": ("wenn Claude auf dich wartet oder etwas meldet", "notification"),
    "Stop": ("wenn Claude mit einer Antwort fertig ist", None),
    "SubagentStart": ("wenn ein Subagent startet", None),
    "SubagentStop": ("wenn ein Subagent fertig ist", None),
    "PreCompact": ("bevor der Gesprächsverlauf zusammengefasst wird", "compact"),
    "PostCompact": ("nachdem der Gesprächsverlauf zusammengefasst wurde", "compact"),
    "SessionStart": ("wenn eine Sitzung startet oder fortgesetzt wird", "session"),
    "SessionEnd": ("wenn eine Sitzung endet", None),
    "Setup": ("bei der Einrichtung eines Projekts", None),
}

# Ereignisse, deren Hook die Aktion verhindern oder Claude weitermachen lassen kann
BLOCKING_EVENTS = {"PreToolUse", "PermissionRequest", "UserPromptSubmit", "Stop", "SubagentStop"}

# Bei diesen Ereignissen landet die Ausgabe des Befehls als Kontext bei Claude
CONTEXT_EVENTS = {"SessionStart", "UserPromptSubmit"}

MATCHER_WORDS = {
    "session": {"startup": "beim Start", "resume": "beim Fortsetzen", "clear": "nach /clear",
                "compact": "nach dem Zusammenfassen"},
    "compact": {"manual": "bei /compact", "auto": "automatisch"},
    "notification": {"permission_prompt": "bei Rechte-Abfragen", "idle_prompt": "wenn Claude wartet",
                     "auth_success": "nach Anmeldung", "elicitation_dialog": "bei Rückfragen"},
}


def describe_when(event: str) -> str:
    if event in EVENTS:
        return EVENTS[event][0]
    return f"beim Ereignis „{event}“"


def describe_matcher(event: str, matcher) -> str:
    """Wobei der Hook greift – z. B. „nur bei Bash“, „bei Edit oder Write“."""
    kind = EVENTS.get(event, (None, None))[1]
    text = matcher if isinstance(matcher, str) else ""
    if text.strip() in ("", "*"):
        return "bei jedem Werkzeug" if kind == "tool" else "immer"
    words = MATCHER_WORDS.get(kind, {})
    parts = [p.strip() for p in text.split("|") if p.strip()]
    if parts and all(re.fullmatch(r"[\w.\-]+", p) for p in parts):
        named = [words.get(p, p) for p in parts]
        joined = named[0] if len(named) == 1 else ", ".join(named[:-1]) + " oder " + named[-1]
        if kind == "tool":
            return f"nur bei {joined}"
        return joined if words else f"nur bei {joined}"
    return f"wenn „{text}“ passt"


# --- Was der Befehl tut ----------------------------------------------------------
_SOUND = re.compile(r"([\w .\-]+\.(?:wav|mp3|ogg|aiff?|m4a))", re.I)
_SCRIPT = re.compile(r"([\w.\-/\\$~{}]+\.(?:py|sh|ps1|js|mjs|cjs|ts|rb|bat|cmd))\b", re.I)

# (Muster, Beschreibung, Risiko) – erstes passendes Muster je Gruppe gewinnt
ACTIONS = [
    (re.compile(r"SoundPlayer|afplay|paplay|aplay|\.wav\b|\.mp3\b|Play-Sound", re.I), "sound", None),
    (re.compile(r"\[console\]::beep|\\a\b|\bbeep\b", re.I), "Piepton ausgeben", None),
    (re.compile(r"notify-send|display notification|BurntToast|ToastNotification|terminal-notifier|\bmsg\s", re.I),
     "Desktop-Benachrichtigung zeigen", None),
    (re.compile(r"\b(prettier|black|gofmt|rustfmt|autopep8|isort)\b|ruff format|--fix\b", re.I),
     "Dateien automatisch formatieren", None),
    (re.compile(r"\b(eslint|ruff|flake8|pylint|mypy|tsc|stylelint|shellcheck)\b|\blint\b", re.I),
     "Code prüfen (Lint/Typen)", None),
    (re.compile(r"\b(pytest|jest|vitest|unittest|mocha|go test|cargo test)\b|npm (run )?test", re.I),
     "Tests ausführen", None),
    (re.compile(r"\bgit\s+push\b", re.I), "Git-Änderungen hochladen (push)", "high"),
    (re.compile(r"\bgit\s+(add|commit)\b", re.I), "Git-Commit anlegen", "medium"),
    (re.compile(r"\b(curl|wget|Invoke-WebRequest|Invoke-RestMethod|iwr|irm)\b|https?://", re.I),
     "Daten an eine Webadresse senden/abrufen", "medium"),
    # in Anführungszeichen ist es nur ein Suchtext (z. B. grep 'rm -rf'), kein Löschbefehl
    (re.compile(r"(?<!['\"])\brm\s+-\w*[rf]|(?<!['\"])\bRemove-Item\b|(?<!['\"])\bdel\s|\brmdir\b", re.I),
     "Dateien löschen", "high"),
    (re.compile(r">>\s*\S|\bOut-File\b|\bAdd-Content\b|\btee\b", re.I), "in eine Datei protokollieren", None),
]


def _action_text(event: str, hook: dict) -> tuple[list[str], str | None]:
    """Liefert (Beschreibungen, Risiko) für einen Hook."""
    htype = hook.get("type") or "command"
    if htype == "prompt":
        prompt = str(hook.get("prompt") or "").strip().replace("\n", " ")
        short = prompt[:70] + ("…" if len(prompt) > 70 else "")
        return [f"lässt Claude per Prompt entscheiden: „{short}“" if short else "lässt Claude per Prompt entscheiden"], None
    if htype == "agent":
        return ["startet einen Prüf-Agenten"], None
    if htype == "http":
        url = str(hook.get("url") or "")
        host = re.sub(r"^https?://", "", url).split("/")[0] or "eine Webadresse"
        return [f"sendet die Hook-Daten an {host}"], "medium"
    if htype != "command":
        return [f"Hook vom Typ „{htype}“"], None

    cmd = str(hook.get("command") or "")
    found, risk = [], None
    rank = {None: 0, "medium": 1, "high": 2}
    for pattern, text, level in ACTIONS:
        if not pattern.search(cmd):
            continue
        if text == "sound":
            m = _SOUND.search(cmd)
            name = re.split(r"[\\/]", m.group(1).strip())[-1] if m else None
            text = f"Ton „{name}“ abspielen" if name else "Ton abspielen"
        if text not in found:
            found.append(text)
        if rank[level] > rank[risk]:
            risk = level
    if not found and event in CONTEXT_EVENTS and re.match(r"\s*(cat|echo|type|Get-Content|printf)\b", cmd, re.I):
        found.append("Text als Zusatz-Kontext an Claude geben")
    if not found:
        m = _SCRIPT.search(cmd)
        if m:
            name = re.split(r"[\\/]", m.group(1))[-1]
            found.append(f"Skript „{name}“ ausführen")
        else:
            first = cmd.strip().split()[0] if cmd.strip() else ""
            first = re.split(r"[\\/]", first.strip("\"'"))[-1]
            found.append(f"Befehl „{first}“ ausführen" if first else "Befehl ausführen")
    return found, risk


def describe_hook(event: str, matcher, hook: dict) -> dict:
    """Kurzbeschreibung eines Hooks: wann · wobei · was (+ Hinweise und Risiko)."""
    hook = hook if isinstance(hook, dict) else {}
    actions, risk = _action_text(event, hook)
    cmd = str(hook.get("command") or "")
    notes = []
    if re.search(r"\bif\b|Test-Path|\[\s*-[efd]\s", cmd, re.I):
        notes.append("mit Bedingung")
    if event in BLOCKING_EVENTS and (re.search(r"exit\s+2\b", cmd) or '"decision"' in cmd
                                     or hook.get("type") in ("prompt", "agent")):
        notes.append("kann die Aktion blockieren")
    if hook.get("async") is True:
        notes.append("läuft im Hintergrund")
    when = describe_when(event)
    where = describe_matcher(event, matcher)
    what = ", ".join(actions)
    summary = when[0].upper() + when[1:]
    if where != "immer":
        summary += f" ({where})"
    summary += f": {what}"
    if notes:
        summary += f" – {', '.join(notes)}"
    return {"when": when, "where": where, "what": what, "notes": notes, "risk": risk, "summary": summary}


# Schlüssel nur für diesen Programmlauf: Die Prüfsumme wird an die Oberfläche
# ausgeliefert und soll keine Rückschlüsse auf maskierte Geheimnisse erlauben.
_SHA_KEY = secrets.token_bytes(32)


def hook_sha(event: str, matcher, hook) -> str:
    """Prüfsumme des unmaskierten Hooks samt Ereignis und Matcher (HMAC, je Programmlauf)."""
    canon = json.dumps([event, matcher if isinstance(matcher, str) else "", hook],
                       sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hmac.new(_SHA_KEY, canon.encode("utf-8"), hashlib.sha256).hexdigest()


def extract_hooks(raw_hooks) -> tuple[list[dict], list[str]]:
    """Zerlegt den (unmaskierten) Eintrag ``hooks`` einer Settings-Datei.

    Liefert (Liste der Hooks, Probleme). Die Hooks enthalten nur maskierte Werte;
    die Prüfsumme wird aus dem unmaskierten Inhalt gebildet.
    """
    hooks, issues = [], []
    if raw_hooks is None:
        return hooks, issues
    if not isinstance(raw_hooks, dict):
        return hooks, ["'hooks' ist kein Objekt"]
    for event, groups in raw_hooks.items():
        if not isinstance(groups, list):
            issues.append(f"'hooks.{event}' ist keine Liste")
            continue
        for g_index, group in enumerate(groups):
            if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
                issues.append(f"'hooks.{event}[{g_index}]' hat keine Liste 'hooks'")
                continue
            matcher = group.get("matcher")
            for h_index, hook in enumerate(group["hooks"]):
                if not isinstance(hook, dict):
                    issues.append(f"'hooks.{event}[{g_index}].hooks[{h_index}]' ist kein Objekt")
                    continue
                masked = mask_secrets(hook)
                hooks.append({
                    "event": event,
                    "matcher": matcher if isinstance(matcher, str) else "",
                    "group": g_index,
                    "index": h_index,
                    "type": hook.get("type") or "command",
                    "command": masked.get("command") or masked.get("url") or masked.get("prompt") or "",
                    "timeout": hook.get("timeout") if isinstance(hook.get("timeout"), (int, float)) else None,
                    "hook": masked,
                    "sha": hook_sha(event, matcher, hook),
                    "description": describe_hook(event, matcher, hook),
                })
    return hooks, issues
