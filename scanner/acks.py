"""Phase 4: Bestätigungen ("Einverstanden"-Haken) speichern.

Jede Bestätigung hängt am Fingerabdruck eines Befunds. Ändert sich der
Unterschied, ändert sich der Fingerabdruck – die alte Bestätigung passt
dann nicht mehr und der Befund erscheint wieder offen.
"""

import json
import threading
from datetime import datetime, timezone
from pathlib import Path

from .fileinfo import atomic_write_bytes


DECISIONS = ("accepted", "rejected", None)


class AckStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._data = self._load()

    def _load(self) -> dict:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, json.JSONDecodeError):
            # Defekte Datei beiseitelegen statt sie zu überschreiben
            try:
                self.path.replace(self.path.with_suffix(".defekt.json"))
            except OSError:
                pass
            return {}
        data = raw.get("acknowledged", {}) if isinstance(raw, dict) else {}
        if not isinstance(data, dict):
            return {}
        # Einträge aus der ersten Version (ohne "decision") galten als Einverstanden
        for entry in data.values():
            if isinstance(entry, dict) and "decision" not in entry:
                entry["decision"] = "accepted"
                entry.setdefault("decided_at", entry.get("acknowledged_at"))
        return data

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(self.path, json.dumps({"version": 1, "acknowledged": self._data},
                                                 indent=2, ensure_ascii=False).encode("utf-8"))

    def all(self) -> dict:
        with self._lock:
            return dict(self._data)

    def set(self, fingerprints, decision, meta_by_fp: dict | None = None) -> dict:
        """decision: "accepted" (Einverstanden), "rejected" (Abgelehnt) oder None (offen).

        Für ältere Aufrufe wird auch True/False angenommen.
        """
        if decision is True:
            decision = "accepted"
        elif decision is False:
            decision = None
        if decision not in DECISIONS:
            raise ValueError(f"Unbekannte Entscheidung: {decision}")
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            for fp in fingerprints:
                if decision:
                    self._data[fp] = {**((meta_by_fp or {}).get(fp) or {}),
                                      "decision": decision, "decided_at": now}
                else:
                    self._data.pop(fp, None)
            self._save()
            return dict(self._data)
