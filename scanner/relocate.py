"""Falsch abgelegte Settings-Datei an die richtige Stelle verschieben.

Ablauf (wie bei den anderen Korrekturen: erst Vorschau, dann nur nach Zustimmung):
  1. plan_relocate(scan, body)    → von wo nach wo; gibt es am Ziel schon eine Datei,
                                     wird sie umbenannt (Name steht schon in der Vorschau)
  2. FixManager.apply_relocate     → verschiebt genau das, was die Vorschau zeigte
  3. FixManager.undo               → verschiebt zurück und gibt der umbenannten Datei
                                     ihren alten Namen wieder

Es wird nur verschoben und umbenannt, nie Inhalt geschrieben oder gelöscht.
"""

import os
from datetime import datetime
from pathlib import Path

from .locations import is_link


class RelocateError(Exception):
    pass


def _sha(path: Path) -> str:
    from .fixes import sha256_bytes
    return sha256_bytes(path.read_bytes())


def _inside(path: Path, folder: Path) -> bool:
    try:
        path.resolve().relative_to(folder.resolve())
        return True
    except ValueError:
        return False


def _free_name(target: Path, now: datetime) -> Path:
    """settings.json → settings.vorher-2026-12-18-1612.json (bei Bedarf mit -2, -3 …)."""
    base = f"{target.stem}.vorher-{now.strftime('%Y-%m-%d-%H%M')}"
    candidate = target.with_name(base + target.suffix)
    n = 2
    while candidate.exists():
        candidate = target.with_name(f"{base}-{n}{target.suffix}")
        n += 1
    return candidate


def move_no_overwrite(src, dst) -> None:
    """Verschiebt/benennt um, ohne eine vorhandene Datei am Ziel zu überschreiben.

    Unter Windows schlägt os.rename dann ohnehin fehl. Unter macOS/Linux würde es still
    überschreiben – dort zuerst einen festen Verweis anlegen (scheitert, wenn das Ziel
    existiert) und danach den alten Namen entfernen. Geht das auf dem Laufwerk nicht
    (z. B. FAT/exFAT), bleibt die Prüfung direkt vor dem Umbenennen.
    """
    src, dst = Path(src), Path(dst)
    if os.name == "nt":
        os.rename(src, dst)
        return
    try:
        os.link(src, dst)
    except FileExistsError:
        raise
    except OSError:
        if dst.exists():
            raise FileExistsError(f"Ziel vorhanden: {dst}")
        os.rename(src, dst)
        return
    os.unlink(src)


def plan_relocate(scan: dict, body: dict, now: datetime | None = None) -> dict:
    project_path = str(body.get("project", ""))
    relative = str(body.get("relative", ""))
    project = next((p for p in scan["projects"]
                    if os.path.normcase(p["path"]) == os.path.normcase(project_path)), None)
    if project is None:
        raise RelocateError("Projekt nicht im Scan – bitte neu scannen")
    entry = next((m for m in project.get("misplaced", []) if m["relative"] == relative), None)
    if entry is None:
        raise RelocateError("Diese Datei ist nicht (mehr) als falsch abgelegt bekannt – bitte neu scannen")

    root = Path(project["path"])
    source = Path(entry["path"])
    target = Path(entry["expected"])
    for p in (source, target, target.parent):
        if is_link(p):
            raise RelocateError(f"{p} ist eine Verknüpfung – wird aus Sicherheitsgründen nicht verändert")
    if not source.is_file():
        raise RelocateError(f"Nicht mehr vorhanden: {source} – bitte neu scannen")
    if not (_inside(source, root) and _inside(target.parent, root)):
        raise RelocateError("Quelle oder Ziel liegt außerhalb des Projekts")
    if target.exists() and not target.is_file():
        raise RelocateError(f"Am Ziel liegt ein Ordner: {target}")

    existing = target.is_file()
    renamed_to = _free_name(target, now or datetime.now()) if existing else None
    return {
        "project": project["path"],
        "project_name": project["relative"],
        "relative": relative,
        "source": str(source),
        "target": str(target),
        "target_relative": entry["expected_relative"],
        "source_sha": _sha(source),
        "existing": existing,
        "existing_sha": _sha(target) if existing else None,
        "renamed_to": str(renamed_to) if renamed_to else None,
        "renamed_name": renamed_to.name if renamed_to else None,
        "hooks": entry["hooks"],
    }


def relocate(plan: dict) -> list[dict]:
    """Führt den Plan aus. Liefert die Einträge fürs Änderungsprotokoll."""
    source, target = Path(plan["source"]), Path(plan["target"])
    files = []
    if plan["existing"]:
        renamed = Path(plan["renamed_to"])
        if renamed.exists():
            raise RelocateError(f"{renamed} ist inzwischen vorhanden – bitte erneut versuchen")
        move_no_overwrite(target, renamed)
        files.append({"path": str(renamed), "moved_from": str(target), "role": "renamed",
                      "sha": plan["existing_sha"], "created": False, "created_dir": False})
    created_dir = not target.parent.exists()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        move_no_overwrite(source, target)   # schlägt fehl, falls dort inzwischen etwas liegt
    except OSError as exc:
        if plan["existing"]:            # erste Umbenennung zurücknehmen
            move_no_overwrite(plan["renamed_to"], target)
        if created_dir:
            try:
                target.parent.rmdir()
            except OSError:
                pass
        raise RelocateError(f"Verschieben fehlgeschlagen: {exc}") from exc
    files.insert(0, {"path": str(target), "moved_from": str(source), "role": "moved",
                     "sha": plan["source_sha"], "created": False, "created_dir": created_dir})
    return files


def check_undo(files: list[dict]) -> None:
    for f in files:
        path = Path(f["path"])
        if is_link(path):
            raise RelocateError(f"{path} ist eine Verknüpfung – wird aus Sicherheitsgründen nicht verändert")
        if not path.is_file() or _sha(path) != f["sha"]:
            raise RelocateError(f"{path} wurde seit dem Verschieben verändert oder entfernt – "
                                "Rückgängig ist nicht mehr sicher möglich")
    moved = next(f for f in files if f["role"] == "moved")
    if Path(moved["moved_from"]).exists():
        raise RelocateError(f"Am alten Ort liegt inzwischen wieder eine Datei: {moved['moved_from']}")


def undo_relocate(files: list[dict]) -> None:
    check_undo(files)
    # erst die verschobene Datei zurück, dann der umbenannten ihren Namen wiedergeben
    for f in sorted(files, key=lambda x: x["role"] != "moved"):
        Path(f["moved_from"]).parent.mkdir(parents=True, exist_ok=True)
        move_no_overwrite(f["path"], f["moved_from"])
        if f.get("created_dir"):
            try:
                Path(f["path"]).parent.rmdir()   # nur wenn leer
            except OSError:
                pass


def describe_relocate(plan: dict) -> tuple[str, str]:
    label = f"{plan['project_name']}: {plan['relative']} → {plan['target_relative']}"
    message = (f"„{plan['relative']}“ wurde nach „{plan['target_relative']}“ verschoben und wird jetzt von "
               "Claude Code gelesen.")
    if plan["existing"]:
        message += (f" Die dort schon vorhandene Datei wurde in „{plan['renamed_name']}“ umbenannt "
                    "(sie wird nicht mehr gelesen).")
    return label, message
