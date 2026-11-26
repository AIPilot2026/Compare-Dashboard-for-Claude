"""Speicherorte: lokal, Netzlaufwerk oder Cloud-Sync – und sicherer Zugriff darauf.

Das Dashboard liest Netzwerk- und Cloud-Ordner ausschließlich über das
Dateisystem mit der Windows-Anmeldung des Users. Es speichert keine
Zugangsdaten und spricht keine Cloud-Schnittstellen direkt an.

Schutzmaßnahmen:
- Zeitlimits, damit ein nicht erreichbarer Server das Dashboard nicht blockiert
- Cloud-Platzhalter („nur online verfügbar“) werden nicht gelesen – sonst
  würde jede Datei heruntergeladen
- Server-Namen werden erkannt, damit nur ausdrücklich vertraute Server
  verwendet werden (Schutz vor Abgreifen der Windows-Anmeldung über fremde
  \\\\server-Pfade)
"""

import os
import stat
import sys
import threading
from pathlib import Path

# Windows-Dateiattribute
FILE_ATTRIBUTE_OFFLINE = 0x1000
FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x40000
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x400000
FILE_ATTRIBUTE_REPARSE_POINT = 0x400
ONLINE_ONLY_MASK = FILE_ATTRIBUTE_OFFLINE | FILE_ATTRIBUTE_RECALL_ON_OPEN | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS

DRIVE_REMOTE = 4

# Zeitlimits (Sekunden)
CHECK_TIMEOUT = 8          # Ordner prüfen in der Einrichtung
ROOT_SCAN_TIMEOUT = 120    # einen Projekt-Ordner komplett scannen

CLOUD_FOLDER_NAMES = ("onedrive", "google drive", "googledrive", "dropbox", "icloud", "icloud drive",
                      "icloudrive", "box", "nextcloud", "owncloud", "sharepoint", "pcloud")
CLOUD_ENV_VARS = ("OneDrive", "OneDriveCommercial", "OneDriveConsumer")


class LocationTimeout(Exception):
    """Ein Speicherort hat nicht rechtzeitig geantwortet."""


def run_with_timeout(fn, timeout: float, *args, **kwargs):
    """Führt fn in einem eigenen Thread aus und bricht nach timeout Sekunden ab.

    Ein hängender Netzwerkzugriff lässt sich in Python nicht abbrechen; der
    Thread läuft im Hintergrund weiter, blockiert aber das Dashboard nicht.
    """
    result = {}

    def target():
        try:
            result["value"] = fn(*args, **kwargs)
        except BaseException as exc:          # noqa: BLE001 – wird im Aufrufer erneut ausgelöst
            result["error"] = exc

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        raise LocationTimeout(f"keine Antwort innerhalb von {int(timeout)} Sekunden")
    if "error" in result:
        raise result["error"]
    return result.get("value")


# --------------------------------------------------------------------------
# Art des Speicherorts
# --------------------------------------------------------------------------

def unc_server(path: str) -> str | None:
    """Servername aus \\\\server\\freigabe\\… oder \\\\?\\UNC\\server\\…"""
    p = str(path).replace("/", "\\")
    if p.upper().startswith("\\\\?\\UNC\\"):
        rest = p[8:]
    elif p.startswith("\\\\?\\") or p.startswith("\\\\.\\"):
        return None                                   # lokaler Geräte-/Langpfad
    elif p.startswith("\\\\"):
        rest = p[2:]
    else:
        return None
    server = rest.split("\\", 1)[0]
    return server.lower() or None


def mapped_drive_target(path: str) -> str | None:
    """Für ein verbundenes Netzlaufwerk (z. B. Z:) den UNC-Pfad dahinter, sonst None."""
    if sys.platform != "win32":
        return None
    drive = os.path.splitdrive(str(path))[0]
    if len(drive) != 2 or drive[1] != ":":
        return None
    try:
        import ctypes
        from ctypes import wintypes
        if ctypes.windll.kernel32.GetDriveTypeW(drive + "\\") != DRIVE_REMOTE:
            return None
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        if ctypes.windll.mpr.WNetGetConnectionW(drive, buf, ctypes.byref(size)) == 0:
            return buf.value
        return "\\\\?\\unbekannt"
    except (OSError, AttributeError):
        return None


def cloud_provider(path: str) -> str | None:
    norm = os.path.normcase(os.path.normpath(str(path)))
    for var in CLOUD_ENV_VARS:
        base = os.environ.get(var)
        if base and (norm == os.path.normcase(base) or norm.startswith(os.path.normcase(base) + os.sep)):
            return "OneDrive"
    for part in Path(norm).parts:
        low = part.lower()
        for name in CLOUD_FOLDER_NAMES:
            if low == name or low.startswith(name + " -") or low.startswith(name + "-"):
                return part
    return None


def classify(path) -> dict:
    """{"kind": "local" | "network" | "cloud", "server": …, "label": …}"""
    text = str(path)
    server = unc_server(text)
    if server:
        return {"kind": "network", "server": server, "label": f"Netzwerkfreigabe \\\\{server}"}
    target = mapped_drive_target(text)
    if target:
        srv = unc_server(target)
        drive = os.path.splitdrive(text)[0]
        return {"kind": "network", "server": srv,
                "label": f"Netzlaufwerk {drive} → {target}" if srv else f"Netzlaufwerk {drive}"}
    provider = cloud_provider(text)
    if provider:
        return {"kind": "cloud", "server": None, "label": f"Cloud-Ordner ({provider})"}
    return {"kind": "local", "server": None, "label": "Lokal"}


# --------------------------------------------------------------------------
# Dateien
# --------------------------------------------------------------------------

def file_attributes(path: Path) -> int:
    try:
        return getattr(os.lstat(path), "st_file_attributes", 0)
    except OSError:
        return 0


def is_online_only(path: Path) -> bool:
    """Cloud-Platzhalter: Lesen würde die Datei erst herunterladen."""
    return bool(file_attributes(path) & ONLINE_ONLY_MASK)


def is_link(path: Path) -> bool:
    """Symlink oder Windows-Verknüpfungspunkt (Junction)."""
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    return bool(getattr(st, "st_file_attributes", 0) & FILE_ATTRIBUTE_REPARSE_POINT
                and not is_online_only(path))     # Cloud-Platzhalter sind auch Reparse-Punkte


def inside(path: Path, base: Path) -> bool:
    """Liegt path (nach Auflösen) wirklich innerhalb von base?"""
    try:
        Path(path).resolve().relative_to(Path(base).resolve())
        return True
    except (ValueError, OSError):
        return False
