"""Hilfsfunktionen zum Lesen von Dateien und Erfassen von Metadaten."""

import hashlib
import os
import time
from datetime import datetime, timezone
from pathlib import Path


def replace_with_retry(src: Path, dst: Path, attempts: int = 10, delay: float = 0.05) -> None:
    """os.replace mit kurzen Wiederholungen.

    Unter Windows kann eine Datei kurz gesperrt sein (Virenschutz, Vorschau,
    Indexdienst). Dann schlägt das Ersetzen fehl – ein zweiter Versuch Millisekunden
    später klappt in aller Regel.
    """
    for attempt in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(delay)


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Schreibt erst in eine Nachbardatei und tauscht dann aus – nie halb geschrieben."""
    path = Path(path)
    tmp = path.with_name(path.name + ".dashboard-tmp")
    tmp.write_bytes(data)
    replace_with_retry(tmp, path)


def file_meta(path: Path) -> dict:
    """Größe, Änderungszeit und SHA-256 einer Datei.

    Der Hash dient später dazu, vor einer Korrektur zu prüfen, ob sich die
    Datei seit dem Scan verändert hat.
    """
    stat = path.stat()
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return {
        "size": stat.st_size,
        "mtime": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
        "sha256": digest,
    }


def read_text(path: Path) -> tuple[str | None, str | None]:
    """Liest eine Textdatei (UTF-8, BOM wird entfernt).

    Gibt (text, None) oder (None, fehlermeldung) zurück.
    """
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return None, f"Datei nicht lesbar: {exc}"
    try:
        return raw.decode("utf-8-sig"), None
    except UnicodeDecodeError:
        return raw.decode("utf-8-sig", errors="replace"), None
