"""Phase 6: Korrekturen an Settings-Dateien – nur mit Vorschau und Zustimmung.

Ablauf:
  1. preview(fingerprint)  → zeigt Vorher/Nachher jeder betroffenen Datei
  2. apply(fingerprint, bestätigte Prüfsummen)
       - Datei darf sich seit Scan und Vorschau nicht verändert haben
       - der Vorschlag muss exakt dem entsprechen, was der User gesehen hat
       - Sicherungskopie in backups\\, dann atomares Schreiben
       - Eintrag im Änderungsprotokoll
  3. undo(change_id)       → stellt die Sicherung wieder her, sofern die Datei
                             seitdem nicht erneut verändert wurde

Managed Settings werden nie verändert.
"""

import difflib
import hashlib
import json
import os
import shutil
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .fileinfo import atomic_write_bytes, read_text
from .locations import classify, is_link
from .settings import strip_jsonc

ALLOWED_NAMES = {"settings.json", "settings.local.json"}


class FixError(Exception):
    """Fehler, der dem User verständlich angezeigt wird."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def line_diff(before: str, after: str) -> list[dict]:
    """Vollständiger zeilenweiser Vergleich für die Anzeige."""
    a, b = before.splitlines(), after.splitlines()
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            for k in range(i2 - i1):
                out.append({"type": " ", "text": a[i1 + k], "a": i1 + k + 1, "b": j1 + k + 1})
            continue
        for k in range(i1, i2):
            out.append({"type": "-", "text": a[k], "a": k + 1, "b": None})
        for k in range(j1, j2):
            out.append({"type": "+", "text": b[k], "a": None, "b": k + 1})
    return out


def find_finding(scan: dict, fingerprint: str):
    analysis = scan["analysis"]
    for f in analysis["global"]["findings"]:
        if f["fingerprint"] == fingerprint:
            return "global", f
    for path, data in analysis["projects"].items():
        for f in data["findings"]:
            if f["fingerprint"] == fingerprint:
                return path, f
    return None, None


def writable_files(scan: dict) -> dict:
    """Alle Settings-Dateien, die verändert werden dürfen (normierter Pfad → Info)."""
    files = {}
    for s in scan["global"]["settings"]:
        files[os.path.normcase(s["path"])] = s
    for p in scan["projects"]:
        for s in p["settings"]:
            files[os.path.normcase(s["path"])] = s
    return {k: v for k, v in files.items()
            if v.get("exists") and v.get("scope") in ("global", "project", "local")
            and Path(v["path"]).name.lower() in ALLOWED_NAMES}


def parse_settings_text(text: str) -> dict:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        try:
            data = json.loads(strip_jsonc(text))
        except json.JSONDecodeError as exc:
            raise FixError(f"Datei kann nicht gelesen werden: {exc}") from None
    if not isinstance(data, dict):
        raise FixError("Datei enthält kein JSON-Objekt")
    return data


def dump_settings(data: dict) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def apply_ops(data: dict, ops: list[dict]) -> dict:
    for op in ops:
        if op["action"] == "rewrite":
            continue
        perms = data.get("permissions")
        rules = perms.get(op["list"]) if isinstance(perms, dict) else None
        if not isinstance(rules, list) or op["raw"] not in rules:
            raise FixError(f"Regel „{op['raw']}“ ist in {op['list']} nicht mehr vorhanden – bitte neu scannen")
        index = rules.index(op["raw"])
        if op["action"] == "remove":
            rules.pop(index)
            if not rules:
                del perms[op["list"]]
        elif op["action"] == "replace":
            rules[index] = op["new"]
        else:
            raise FixError(f"Unbekannte Aktion: {op['action']}")
    return data


class FixManager:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.backup_dir = self.data_dir / "backups"
        self.log_path = self.data_dir / "aenderungen.json"
        self._lock = threading.Lock()

    # --- Protokoll -----------------------------------------------------------
    def changes(self) -> list[dict]:
        try:
            data = json.loads(self.log_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, json.JSONDecodeError):
            return []
        return data.get("changes", []) if isinstance(data, dict) else []

    def _save_changes(self, changes: list[dict]) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(self.log_path, json.dumps({"version": 1, "changes": changes},
                                                     indent=2, ensure_ascii=False).encode("utf-8"))

    # --- Vorschau ----------------------------------------------------------------
    def preview(self, scan: dict, fingerprint: str) -> dict:
        scope, finding = find_finding(scan, fingerprint)
        if finding is None:
            raise FixError("Befund nicht gefunden – bitte neu scannen")
        fix = finding.get("fix")
        if not fix:
            raise FixError("Für diesen Befund gibt es keine automatische Korrektur")

        allowed = writable_files(scan)
        by_path = {}
        for op in fix["ops"]:
            by_path.setdefault(os.path.normcase(op["path"]), []).append(op)

        files = []
        for key, ops in by_path.items():
            info = allowed.get(key)
            if info is None:
                raise FixError(f"Diese Datei darf nicht verändert werden: {ops[0]['path']}")
            path = Path(info["path"])
            if is_link(path):
                raise FixError(f"{path} ist eine Verknüpfung – wird aus Sicherheitsgründen nicht verändert")
            try:
                raw = path.read_bytes()
            except OSError as exc:
                raise FixError(f"Datei nicht lesbar: {exc}") from None
            before_sha = sha256_bytes(raw)
            if before_sha != info.get("sha256"):
                raise FixError(f"{path} hat sich seit dem Scan geändert – bitte neu scannen")
            before, _ = read_text(path)
            after = dump_settings(apply_ops(parse_settings_text(before), ops))
            files.append({
                "path": str(path),
                "location": classify(path),
                "scope": info["scope"],
                "before_sha": before_sha,
                "after_sha": sha256_text(after),
                "after": after,
                "diff": line_diff(before, after),
            })

        return {
            "fingerprint": fingerprint,
            "scope": scope,
            "label": fix["label"],
            "title": finding["title"],
            "message": finding["message"],
            "files": files,
            # Dateien auf Netzlaufwerken/Cloud betreffen oft auch andere Personen
            "shared": any(f["location"]["kind"] != "local" for f in files),
        }

    # --- Anwenden ------------------------------------------------------------------
    def apply(self, scan: dict, fingerprint: str, confirmed: dict, confirm_shared: bool = False) -> dict:
        """confirmed: {Pfad: after_sha} – genau das, was in der Vorschau gezeigt wurde.

        confirm_shared: muss bei Dateien auf Netzlaufwerken/in der Cloud ausdrücklich
        gesetzt sein (der User hat bestätigt, dass die Änderung andere betreffen kann).
        """
        with self._lock:
            proposal = self.preview(scan, fingerprint)
            if proposal["shared"] and confirm_shared is not True:
                raise FixError("Die Datei liegt auf einem Netzlaufwerk oder in der Cloud – "
                               "bitte ausdrücklich bestätigen, dass die Änderung andere betreffen kann")
            confirmed = {os.path.normcase(k): v for k, v in (confirmed or {}).items()}
            for f in proposal["files"]:
                if confirmed.get(os.path.normcase(f["path"])) != f["after_sha"]:
                    raise FixError("Der Vorschlag hat sich seit der Vorschau geändert – bitte erneut ansehen")

            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            change_id = uuid.uuid4().hex[:12]
            self.backup_dir.mkdir(parents=True, exist_ok=True)
            written = []
            for n, f in enumerate(proposal["files"]):
                path = Path(f["path"])
                backup = self.backup_dir / f"{stamp}_{change_id}_{n}_{f['scope']}_{path.name}"
                shutil.copy2(path, backup)
                atomic_write_bytes(path, f["after"].encode("utf-8"))
                written.append({"path": str(path), "backup": str(backup),
                                "before_sha": f["before_sha"], "after_sha": f["after_sha"]})

            entry = {
                "id": change_id,
                "time": datetime.now(timezone.utc).isoformat(),
                "fingerprint": fingerprint,
                "label": proposal["label"],
                "title": proposal["title"],
                "message": proposal["message"],
                "files": written,
                "undone": None,
            }
            self._save_changes(self.changes() + [entry])
            return entry

    # --- Hooks kopieren/verschieben ------------------------------------------------
    def apply_hook_transfer(self, scan: dict, body: dict, confirmed: dict, confirm_shared: bool = False) -> dict:
        """Schreibt genau die Vorschau aus hooktransfer.preview_transfer (mit Sicherung)."""
        from .hooktransfer import describe_transfer, preview_transfer
        with self._lock:
            proposal = preview_transfer(scan, body)
            if proposal["shared"] and confirm_shared is not True:
                raise FixError("Eine betroffene Datei liegt auf einem Netzlaufwerk oder in der Cloud – "
                               "bitte ausdrücklich bestätigen, dass die Änderung andere betreffen kann")
            confirmed = {os.path.normcase(k): v for k, v in (confirmed or {}).items()}
            for f in proposal["files"]:
                if confirmed.get(os.path.normcase(f["path"])) != f["after_sha"]:
                    raise FixError("Der Vorschlag hat sich seit der Vorschau geändert – bitte erneut ansehen")

            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            change_id = uuid.uuid4().hex[:12]
            self.backup_dir.mkdir(parents=True, exist_ok=True)
            written = []
            # Ziele zuerst, die Quelle (beim Verschieben) zuletzt: schlägt unterwegs etwas
            # fehl, ist der Hook höchstens doppelt vorhanden, aber nie verloren.
            for n, f in enumerate(proposal["files"]):
                path = Path(f["path"])
                backup = None
                created_dir = False
                if f["created"]:
                    if path.exists():
                        raise FixError(f"{path} ist inzwischen vorhanden – bitte neu scannen")
                    created_dir = not path.parent.exists()
                    path.parent.mkdir(parents=True, exist_ok=True)
                else:
                    backup = self.backup_dir / f"{stamp}_{change_id}_{n}_{f['scope']}_{path.name}"
                    shutil.copy2(path, backup)
                atomic_write_bytes(path, f["after"].encode("utf-8"))
                written.append({"path": str(path), "backup": str(backup) if backup else None,
                                "created": f["created"], "created_dir": created_dir, "role": f["role"],
                                "before_sha": f["before_sha"], "after_sha": f["after_sha"]})

            label, message = describe_transfer(proposal)
            entry = {
                "id": change_id,
                "time": datetime.now(timezone.utc).isoformat(),
                "kind": "hook-" + proposal["mode"],
                "fingerprint": None,
                "label": label,
                "title": label,
                "message": message,
                "files": written,
                "undone": None,
            }
            self._save_changes(self.changes() + [entry])
            return entry

    def apply_relocate(self, scan: dict, body: dict) -> dict:
        """Verschiebt eine falsch abgelegte Settings-Datei – genau wie in der Vorschau gezeigt."""
        from .relocate import RelocateError, describe_relocate, plan_relocate, relocate
        with self._lock:
            try:
                plan = plan_relocate(scan, body)
            except RelocateError as exc:
                raise FixError(str(exc)) from exc
            seen = body.get("confirmed") or {}
            if (seen.get("source_sha") != plan["source_sha"]
                    or bool(seen.get("existing")) != plan["existing"]
                    or seen.get("existing_sha") != plan["existing_sha"]):
                raise FixError("Die Dateien haben sich seit der Rückfrage geändert – bitte erneut versuchen")
            try:
                files = relocate(plan)
            except (RelocateError, OSError) as exc:
                raise FixError(str(exc)) from exc
            label, message = describe_relocate(plan)
            entry = {
                "id": uuid.uuid4().hex[:12],
                "time": datetime.now(timezone.utc).isoformat(),
                "kind": "relocate",
                "fingerprint": None,
                "label": label,
                "title": label,
                "message": message,
                "files": files,
                "relocate": {k: plan[k] for k in ("target", "existing", "renamed_to", "renamed_name",
                                                  "target_relative", "relative", "project_name")},
                "undone": None,
            }
            self._save_changes(self.changes() + [entry])
            return entry

    # --- Rückgängig ----------------------------------------------------------------
    def undo(self, change_id: str) -> dict:
        with self._lock:
            changes = self.changes()
            entry = next((c for c in changes if c["id"] == change_id), None)
            if entry is None:
                raise FixError("Änderung nicht gefunden")
            if entry.get("undone"):
                raise FixError("Diese Änderung wurde bereits rückgängig gemacht")
            if entry.get("kind") == "relocate":
                from .relocate import RelocateError, undo_relocate
                try:
                    undo_relocate(entry["files"])
                except (RelocateError, OSError) as exc:
                    raise FixError(str(exc)) from exc
                entry["undone"] = datetime.now(timezone.utc).isoformat()
                self._save_changes(changes)
                return entry
            for f in entry["files"]:
                path = Path(f["path"])
                if not f.get("created"):
                    backup = Path(f.get("backup") or "")
                    if not f.get("backup") or not backup.is_file():
                        raise FixError(f"Sicherung fehlt: {backup}")
                if is_link(path):
                    raise FixError(f"{path} ist eine Verknüpfung – wird aus Sicherheitsgründen nicht verändert")
                if not path.is_file() or sha256_bytes(path.read_bytes()) != f["after_sha"]:
                    raise FixError(f"{path} wurde seit der Änderung erneut verändert – "
                                   "Rückgängig ist nicht mehr sicher möglich")
            for f in entry["files"]:
                if f.get("created"):
                    Path(f["path"]).unlink()      # vom Dashboard angelegt → wieder entfernen
                    if f.get("created_dir"):
                        try:
                            Path(f["path"]).parent.rmdir()   # nur wenn leer
                        except OSError:
                            pass
                else:
                    atomic_write_bytes(Path(f["path"]), Path(f["backup"]).read_bytes())
            entry["undone"] = datetime.now(timezone.utc).isoformat()
            self._save_changes(changes)
            return entry
