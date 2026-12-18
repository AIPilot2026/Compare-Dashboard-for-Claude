"""Lokaler Webserver für das Dashboard.

GET  /api/scan          → letztes Scan-Ergebnis inkl. Bestätigungen
POST /api/rescan        → neu scannen
POST /api/ack           → Befunde bestätigen / Bestätigung aufheben   (Phase 4)
POST /api/diff          → zwei Markdown- oder Settings-Dateien vergleichen (Phase 5)
POST /api/fix/preview   → Korrekturvorschlag mit Vorher/Nachher        (Phase 6)
POST /api/fix/apply     → Korrektur nach Zustimmung schreiben          (Phase 6)
GET  /api/changes       → Änderungsprotokoll                           (Phase 6)
POST /api/undo          → Änderung rückgängig machen                   (Phase 6)
POST /api/hooks/preview → Hook kopieren/verschieben: Vorschau
POST /api/hooks/apply   → Hook kopieren/verschieben nach Zustimmung schreiben
POST /api/relocate/preview → Rückfrage: falsch abgelegte Settings-Datei verschieben (von → nach)
POST /api/relocate/apply   → nach Zustimmung verschieben (vorhandene Zieldatei wird umbenannt)
POST /api/heartbeat     → Lebenszeichen eines Browser-Tabs (bzw. Abmeldung beim Schließen)
POST /api/open          → Datei/Ordner aus dem Scan mit dem Standardprogramm öffnen
POST /api/config        → Ablageorte speichern und neu scannen
POST /api/check-folder  → Ordner prüfen (Vorschau der Unterordner)
POST /api/pick-folder   → Ordner-Auswahldialog des Betriebssystems öffnen

Sicherheit: Der Server lauscht nur auf 127.0.0.1. Jede Anfrage muss als
Host localhost tragen (Schutz vor DNS-Rebinding). Jede /api-Anfrage braucht
den Sitzungsschlüssel (Header "X-Dashboard-Token"), der bei jedem Start neu
erzeugt und nur dem geöffneten Browserfenster mitgegeben wird. POST-Anfragen
brauchen zusätzlich eine localhost-Herkunft und den Header "X-Dashboard: 1".
"""

import gzip
import hmac
import json
import os
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from scanner.acks import DECISIONS, AckStore
from scanner.fileinfo import read_text
from scanner.locations import is_link
from scanner.fixes import FixError, FixManager, find_finding, line_diff, parse_settings_text
from scanner.hooktransfer import preview_transfer
from scanner.settings import mask_secrets
from scanner.userconfig import ConfigError, check_folder, default_config

UI_DIR = Path(__file__).resolve().parent / "ui"

# Feste Liste der ausgelieferten Oberflächen-Dateien. Es wird nichts anderes aus
# dem Ordner ausgeliefert (kein Verzeichnis-Listing, keine anderen Dateien), und
# jede Datei wird vollständig gelesen und in einem Stück gesendet.
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/markdown.js": ("markdown.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}
MAX_BODY = 1_000_000

# Wird erhöht, sobald sich die Schnittstelle zwischen Oberfläche und Server ändert.
# Die Oberfläche prüft den Wert und warnt, wenn ein veralteter Server läuft.
#   1 = Phasen 3–7   2 = Entscheidung „Abgelehnt“   3 = Dateien öffnen
#   4 = Settings-Dateien im Datei-Vergleich   5 = Ablageorte wählbar
#   6 = Sitzungsschlüssel, Netzwerk-Ordner   7 = Hooks: Übersicht, Kopieren/Verschieben
#   8 = Lebenszeichen der Tabs (Server beendet sich, wenn kein Tab mehr offen ist)
#   9 = Falsch abgelegte Settings-Datei richtig ablegen
API_VERSION = 9

# Wird in einem eigenen Python-Prozess ausgeführt: Tk darf nicht im
# Server-Thread laufen, und so kann ein hängender Dialog den Server nicht blockieren.
_PICKER_SCRIPT = r"""
import sys, tkinter as tk
from tkinter import filedialog
root = tk.Tk()
root.withdraw()
root.attributes("-topmost", True)
root.lift()
root.focus_force()
path = filedialog.askdirectory(parent=root, initialdir=sys.argv[1] or None,
                               title=sys.argv[2], mustexist=True)
sys.stdout.write(path or "")
"""


def pick_folder_dialog(initial: str, title: str) -> str | None:
    """Öffnet den Ordner-Auswahldialog des Betriebssystems und liefert den Pfad (oder None)."""
    import subprocess
    import sys
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    try:
        result = subprocess.run([sys.executable, "-c", _PICKER_SCRIPT, initial or "", title],
                                capture_output=True, text=True, encoding="utf-8",
                                timeout=600, env=env)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise FixError(f"Ordnerdialog konnte nicht geöffnet werden: {exc}") from None
    if result.returncode != 0:
        raise FixError("Ordnerdialog nicht verfügbar – bitte den Pfad von Hand eintragen")
    chosen = result.stdout.strip()
    return os.path.normpath(chosen) if chosen else None


def settings_text(path: str) -> str:
    """Settings-Datei für den Vergleich: einheitlich formatiert, geheime Werte maskiert.

    Gleiche Formatierung macht den Vergleich aussagekräftig (nur echte Unterschiede).
    Ist die Datei nicht lesbar, wird der Rohtext gezeigt.
    """
    text, error = read_text(Path(path))
    if error:
        return f"[{error}]"
    try:
        data = parse_settings_text(text)
    except FixError:
        return text
    masked = {k: mask_secrets(v, k) for k, v in data.items()}
    return json.dumps(masked, indent=2, ensure_ascii=False) + "\n"


def open_with_system(path: str) -> None:
    """Öffnet Datei/Ordner mit dem Standardprogramm des Betriebssystems."""
    if hasattr(os, "startfile"):          # Windows
        os.startfile(path)                 # noqa: S606 – nur geprüfte Pfade
    else:
        import subprocess
        import sys
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path])


class ScanState:
    """Hält das aktuelle Scan-Ergebnis; scan_fn erzeugt ein neues."""

    def __init__(self, scan_fn, on_result=None):
        self._scan_fn = scan_fn
        self._on_result = on_result
        self._lock = threading.Lock()
        self._result = None

    def rescan(self) -> dict:
        with self._lock:
            self._result = self._scan_fn()
            if self._on_result:
                self._on_result(self._result)
            return self._result

    def get(self) -> dict:
        with self._lock:
            result = self._result
        return result if result is not None else self.rescan()


class TabTracker:
    """Merkt sich, welche Browser-Tabs das Dashboard gerade offen haben.

    Jeder Tab meldet sich regelmäßig (Lebenszeichen) und beim Schließen ab. Ist kein
    Tab mehr offen, kann sich der Server beenden und den Port freigeben:
      - nach einer Abmeldung erst nach ``grace`` Sekunden – ein Neuladen (F5) meldet
        den Tab kurz ab und gleich wieder an,
      - ohne Abmeldung (Browser abgestürzt) nach ``timeout`` Sekunden ohne Lebenszeichen.
    Solange sich nie ein Tab gemeldet hat, wird nie beendet. Schlief der Rechner
    (große Lücke zwischen zwei Prüfungen), zählt das nicht als Stille.
    """

    def __init__(self, grace: float = 10.0, timeout: float = 150.0, clock=time.monotonic):
        self.grace = grace
        self.timeout = timeout
        self.clock = clock
        self._lock = threading.Lock()
        self._tabs: dict[str, float] = {}
        self._ever = False
        self._empty_since = None
        self._last_check = None

    def seen(self, tab: str) -> None:
        with self._lock:
            self._tabs[tab] = self.clock()
            self._ever = True
            self._empty_since = None

    def closed(self, tab: str) -> None:
        with self._lock:
            self._tabs.pop(tab, None)
            if not self._tabs:
                self._empty_since = self.clock()

    def active(self) -> int:
        with self._lock:
            return len(self._tabs)

    def should_stop(self, check_interval: float = 2.0) -> bool:
        """Regelmäßig aufrufen (etwa alle ``check_interval`` Sekunden)."""
        with self._lock:
            now = self.clock()
            # Rechner hat geschlafen: Zeit ist weitergelaufen, ohne dass Tabs sich
            # melden konnten – das ist kein Zeichen, dass sie geschlossen wurden.
            if self._last_check is not None and now - self._last_check > max(30.0, 10 * check_interval):
                self._tabs = {tab: now for tab in self._tabs}
                if self._empty_since is not None:
                    self._empty_since = now
            self._last_check = now
            if not self._ever:
                return False
            for tab, last in list(self._tabs.items()):
                if now - last > self.timeout:
                    del self._tabs[tab]
                    if not self._tabs:
                        self._empty_since = last + self.timeout
            if self._tabs:
                return False
            return self._empty_since is not None and now - self._empty_since >= self.grace


class DashboardApp:
    def __init__(self, state: ScanState, data_dir: Path, demo: bool = False, opener=open_with_system,
                 config_store=None, picker=pick_folder_dialog):
        self.state = state
        self.demo = demo
        self.opener = opener
        self.config_store = config_store      # None = Ablageorte nicht änderbar (Demo)
        self.picker = picker
        self._picker_lock = threading.Lock()
        # Sitzungsschlüssel: nur wer ihn kennt (das vom Dashboard geöffnete
        # Browserfenster), erhält Antworten. Andere Programme, andere Windows-
        # Benutzer oder Webseiten können das Dashboard so nicht nutzen.
        self.token = secrets.token_urlsafe(32)
        self.acks = AckStore(Path(data_dir) / "bestaetigungen.json")
        self.fixes = FixManager(data_dir)
        self.tabs = TabTracker()

    def token_ok(self, presented: str | None) -> bool:
        return bool(presented) and hmac.compare_digest(presented.encode("utf-8"), self.token.encode("utf-8"))

    def scan_payload(self, result=None) -> dict:
        result = result if result is not None else self.state.get()
        return {**result, "demo": self.demo, "acks": self.acks.all(), "api_version": API_VERSION,
                "config": self.config_info()}

    # --- Ablageorte ---------------------------------------------------------------
    def config_info(self) -> dict:
        if self.config_store is None:
            scan = self.state.get()
            return {"editable": False, "needs_setup": False,
                    "project_roots": scan["sources"]["project_roots"],
                    "global_dir": scan["sources"]["global_dir"], "defaults": None}
        saved = self.config_store.load()
        current = self.config_store.effective()
        return {"editable": True, "needs_setup": saved is None,
                "project_roots": current["project_roots"], "global_dir": current["global_dir"],
                "trusted_servers": current.get("trusted_servers", []),
                "defaults": default_config(),
                "config_path": str(self.config_store.path)}

    def set_config(self, body: dict) -> dict:
        if self.config_store is None:
            raise FixError("Im Demo-Modus sind die Ablageorte fest vorgegeben")
        try:
            self.config_store.save(body)
        except ConfigError as exc:
            raise FixError(str(exc)) from None
        return self.scan_payload(self.state.rescan())

    def check_folder(self, body: dict) -> dict:
        trusted = body.get("trusted_servers") or []
        if not isinstance(trusted, list):
            trusted = []
        return check_folder(body.get("path", ""), [str(s) for s in trusted])

    def pick_folder(self, body: dict) -> dict:
        if not self._picker_lock.acquire(blocking=False):
            raise FixError("Es ist bereits ein Ordnerdialog geöffnet")
        try:
            title = str(body.get("title") or "Ordner wählen")[:120]
            path = self.picker(str(body.get("initial") or ""), title)
        finally:
            self._picker_lock.release()
        return {"path": path, "check": check_folder(path) if path else None}

    # --- Phase 4 ---------------------------------------------------------------
    def ack(self, body: dict) -> dict:
        fps = body.get("fingerprints")
        if fps is None and body.get("fingerprint"):
            fps = [body["fingerprint"]]
        if not isinstance(fps, list) or not fps or not all(isinstance(x, str) for x in fps):
            raise FixError("fingerprints fehlt")
        if "decision" in body:
            decision = body["decision"]
        else:   # ältere Form: {"acknowledged": true/false}
            decision = "accepted" if body.get("acknowledged", True) else None
        if decision not in DECISIONS:
            raise FixError("Ungültige Entscheidung")
        scan = self.state.get()
        meta = {}
        for fp in fps:
            scope, f = find_finding(scan, fp)
            if f is None and decision:
                raise FixError("Befund nicht gefunden – bitte neu scannen")
            if f is not None:
                meta[fp] = {"scope": scope, "type": f["type"], "title": f["title"],
                            "rule_key": f["rule_key"], "message": f["message"]}
        return {"acks": self.acks.set(fps, decision, meta)}

    # --- Phase 5: Datei-Vergleich (Markdown und Settings) -------------------------
    def compare_index(self) -> dict:
        """Normierter Pfad → Funktion, die den (ggf. maskierten) Text liefert."""
        scan = self.state.get()
        index = {}
        md = list(scan["global"]["markdown"])
        settings = list(scan["managed"]["settings"]) + list(scan["global"]["settings"])
        for p in scan["projects"]:
            md += p["markdown"]
            settings += p["settings"]
        for m in md:
            index[os.path.normcase(m["path"])] = (m["path"], lambda m=m: m.get("content") or "")
        for s in settings:
            if s.get("exists"):
                index[os.path.normcase(s["path"])] = (s["path"], lambda s=s: settings_text(s["path"]))
        return index

    def diff(self, body: dict) -> dict:
        index = self.compare_index()
        a = index.get(os.path.normcase(str(body.get("a", ""))))
        b = index.get(os.path.normcase(str(body.get("b", ""))))
        if a is None or b is None:
            raise FixError("Datei ist nicht Teil des Scans – bitte neu scannen")
        a, a_text = a[0], a[1]()
        b, b_text = b[0], b[1]()
        lines = line_diff(a_text, b_text)
        return {"a": a, "b": b, "lines": lines,
                "added": sum(1 for x in lines if x["type"] == "+"),
                "removed": sum(1 for x in lines if x["type"] == "-")}

    # --- Dateien öffnen ---------------------------------------------------------
    def openable_paths(self) -> set[str]:
        """Nur Dateien und Ordner, die das Dashboard selbst anzeigt."""
        scan = self.state.get()
        paths = [scan["global"]["path"]]
        paths += [s["path"] for s in scan["managed"]["settings"] + scan["global"]["settings"]]
        paths += [m["path"] for m in scan["global"]["markdown"]]
        paths += [m["source"] for m in scan["global"].get("mcp", [])]
        for p in scan["projects"]:
            paths.append(p["path"])
            paths += [s["path"] for s in p["settings"]]
            paths += [m["path"] for m in p["markdown"]]
            paths += [m["source"] for m in p.get("mcp", [])]
            paths += [m["path"] for m in p.get("misplaced", [])]
        for change in self.fixes.changes():
            for f in change.get("files", []):
                paths += [f.get("path", ""), f.get("backup", "")]
        return {os.path.normcase(os.path.normpath(x)) for x in paths if x}

    def open_path(self, body: dict) -> dict:
        raw = str(body.get("path", ""))
        key = os.path.normcase(os.path.normpath(raw)) if raw else ""
        if not key or key not in self.openable_paths():
            raise FixError("Dieser Pfad gehört nicht zum Scan und wird nicht geöffnet")
        if not os.path.exists(raw):
            raise FixError(f"Nicht vorhanden: {raw}")
        # Nur Ordner sowie .md/.json-Dateien öffnen – nie etwas Ausführbares,
        # auch wenn eine Freigabe manipuliert wäre. Verknüpfungen werden nie geöffnet.
        if is_link(Path(raw)):
            raise FixError("Verknüpfungen werden aus Sicherheitsgründen nicht geöffnet")
        if not os.path.isdir(raw) and Path(raw).suffix.lower() not in (".md", ".json"):
            raise FixError("Dieser Dateityp wird aus Sicherheitsgründen nicht geöffnet")
        try:
            self.opener(raw)
        except OSError as exc:
            raise FixError(f"Konnte nicht geöffnet werden: {exc}") from None
        return {"opened": raw}

    # --- Phase 6 ---------------------------------------------------------------
    def fix_preview(self, body: dict) -> dict:
        proposal = self.fixes.preview(self.state.get(), str(body.get("fingerprint", "")))
        for f in proposal["files"]:
            f.pop("after", None)   # Inhalt nur als Diff ausliefern
        return proposal

    def fix_apply(self, body: dict) -> dict:
        entry = self.fixes.apply(self.state.get(), str(body.get("fingerprint", "")),
                                 body.get("confirmed") or {},
                                 confirm_shared=body.get("confirm_shared") is True)
        return {"change": entry, "scan": self.scan_payload(self.state.rescan())}

    # --- Lebenszeichen der Browser-Tabs ----------------------------------------------
    def heartbeat(self, body: dict) -> dict:
        tab = body.get("tab")
        if not isinstance(tab, str) or not 8 <= len(tab) <= 64:
            raise FixError("tab fehlt")
        if body.get("closing") is True:
            self.tabs.closed(tab)
        else:
            self.tabs.seen(tab)
        return {"ok": True}

    # --- Hooks kopieren/verschieben ------------------------------------------------
    def hooks_preview(self, body: dict) -> dict:
        proposal = preview_transfer(self.state.get(), body)
        for f in proposal["files"]:
            f.pop("after", None)   # Inhalt nur als (maskierter) Diff ausliefern
        return proposal

    def hooks_apply(self, body: dict) -> dict:
        entry = self.fixes.apply_hook_transfer(self.state.get(), body, body.get("confirmed") or {},
                                               confirm_shared=body.get("confirm_shared") is True)
        return {"change": entry, "scan": self.scan_payload(self.state.rescan())}

    # --- Falsch abgelegte Settings-Datei verschieben ------------------------------
    def relocate_preview(self, body: dict) -> dict:
        from scanner.relocate import RelocateError, plan_relocate
        try:
            return plan_relocate(self.state.get(), body)
        except RelocateError as exc:
            raise FixError(str(exc)) from exc

    def relocate_apply(self, body: dict) -> dict:
        entry = self.fixes.apply_relocate(self.state.get(), body)
        return {"change": entry, "scan": self.scan_payload(self.state.rescan())}

    def undo(self, body: dict) -> dict:
        entry = self.fixes.undo(str(body.get("id", "")))
        return {"change": entry, "scan": self.scan_payload(self.state.rescan())}


def make_handler(app: DashboardApp):
    post_routes = {
        "/api/rescan": lambda body: app.scan_payload(app.state.rescan()),
        "/api/ack": app.ack,
        "/api/diff": app.diff,
        "/api/fix/preview": app.fix_preview,
        "/api/fix/apply": app.fix_apply,
        "/api/undo": app.undo,
        "/api/hooks/preview": app.hooks_preview,
        "/api/hooks/apply": app.hooks_apply,
        "/api/heartbeat": app.heartbeat,
        "/api/relocate/preview": app.relocate_preview,
        "/api/relocate/apply": app.relocate_apply,
        "/api/open": app.open_path,
        "/api/config": app.set_config,
        "/api/check-folder": app.check_folder,
        "/api/pick-folder": app.pick_folder,
    }

    class Handler(BaseHTTPRequestHandler):
        server_version = "DashboardFuerClaude"
        sys_version = ""

        def send_static(self, path: str) -> None:
            name, content_type = STATIC_FILES[path]
            try:
                body = (UI_DIR / name).read_bytes()
            except OSError:
                return self.send_error(404)
            self.send_body(body, content_type)

        # --- Sicherheit -------------------------------------------------
        def allowed_hosts(self) -> set[str]:
            port = self.server.server_address[1]
            return {f"127.0.0.1:{port}", f"localhost:{port}"}

        def host_ok(self) -> bool:
            return self.headers.get("Host", "") in self.allowed_hosts()

        def post_ok(self) -> bool:
            origin = self.headers.get("Origin")
            if origin is not None and urlsplit(origin).netloc not in self.allowed_hosts():
                return False
            return self.headers.get("X-Dashboard") == "1"

        # --- Antworten --------------------------------------------------
        def send_body(self, body: bytes, content_type: str, status: int = 200, extra=()) -> None:
            """Antwort senden – komprimiert, wenn der Browser es kann.

            Hintergrund: Auf manchen Rechnern (VPN-Clients, Sicherheitssoftware)
            bleiben lokale Übertragungen über 64 KB gelegentlich ~20 s hängen.
            Komprimiert bleiben die Antworten meist weit darunter – und laden schneller.
            """
            gz = "gzip" in (self.headers.get("Accept-Encoding") or "").lower() and len(body) > 1024
            if gz:
                body = gzip.compress(body, compresslevel=6)
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Vary", "Accept-Encoding")
            if gz:
                self.send_header("Content-Encoding", "gzip")
            for key, value in extra:
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)
            self.wfile.flush()

        def send_json(self, data, status: int = 200) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_body(body, "application/json; charset=utf-8", status, [("Cache-Control", "no-store")])

        def end_headers(self):
            # Oberfläche nie aus dem Browser-Zwischenspeicher nehmen, ohne nachzufragen –
            # sonst passen nach einem Update Oberfläche und Server nicht zusammen.
            if not urlsplit(self.path).path.startswith("/api/"):
                self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; style-src 'self'; script-src 'self'; "
                             "img-src 'self' data:; frame-ancestors 'none'")
            super().end_headers()

        def read_body(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                raise FixError("Anfrage zu groß")
            if not length:
                return {}
            try:
                data = json.loads(self.rfile.read(length).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise FixError("Ungültige Anfrage") from None
            if not isinstance(data, dict):
                raise FixError("Ungültige Anfrage")
            return data

        def token_ok(self) -> bool:
            return app.token_ok(self.headers.get("X-Dashboard-Token"))

        def discard_body(self) -> None:
            """Unbenutzten Anfrage-Inhalt lesen – sonst bricht Windows die Verbindung ab."""
            try:
                length = min(int(self.headers.get("Content-Length") or 0), MAX_BODY)
            except ValueError:
                length = 0
            if length:
                self.rfile.read(length)

        def send_token_error(self):
            return self.send_json({"error": "Sitzungsschlüssel fehlt oder ist abgelaufen – bitte das "
                                            "Dashboard über den Link im Terminal öffnen.",
                                   "code": "token"}, 401)

        def do_GET(self):
            if not self.host_ok():
                return self.send_error(403, "Nur über localhost erreichbar")
            path = urlsplit(self.path).path
            if path.startswith("/api/") and not self.token_ok():
                return self.send_token_error()
            if path == "/api/scan":
                return self.send_json(app.scan_payload())
            if path == "/api/changes":
                return self.send_json({"changes": app.fixes.changes()})
            if path.startswith("/api/"):
                return self.send_error(404)
            if path in STATIC_FILES:
                return self.send_static(path)
            return self.send_error(404)

        def do_POST(self):
            if not (self.host_ok() and self.post_ok()):
                return self.send_error(403, "Nur über das Dashboard erreichbar")
            if not self.token_ok():
                self.discard_body()
                return self.send_token_error()
            route = post_routes.get(urlsplit(self.path).path)
            if route is None:
                return self.send_error(404)
            try:
                return self.send_json(route(self.read_body()))
            except FixError as exc:
                return self.send_json({"error": str(exc)}, 409)

        def log_message(self, fmt, *args):
            pass  # ruhige Konsole

    return Handler


class LocalServer(ThreadingHTTPServer):
    """Webserver, der seinen Port exklusiv belegt.

    Unter Windows erlaubt die übliche Einstellung SO_REUSEADDR, dass ein zweiter
    Dashboard-Start denselben Port noch einmal belegt. Dann landen Anfragen mal beim
    einen, mal beim anderen Prozess – mit dem Schlüssel des falschen erscheint
    „Zugang geschützt“. Deshalb dort SO_EXCLUSIVEADDRUSE und kein SO_REUSEADDR:
    ein zweiter Start bekommt einen Fehler und weicht auf einen anderen Port aus.
    """
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        import socket
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def create_server(app: DashboardApp, port: int) -> ThreadingHTTPServer:
    return LocalServer(("127.0.0.1", port), make_handler(app))
