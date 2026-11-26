"""Dashboard für Claude – Startpunkt.

    python dashboard.py               → scannt, startet das Dashboard im Browser
    python dashboard.py --demo        → dasselbe mit Beispieldaten
    python dashboard.py scan          → nur scannen, Ergebnis in data\\scan.json
"""

import argparse
import json
import os
import shutil
import sys
import webbrowser
from pathlib import Path

from scanner.config import DATA_DIR, LEGACY_DATA_DIR
from scanner.scan import run_scan, write_scan
from scanner.userconfig import ConfigStore

BASE_DIR = Path(__file__).resolve().parent
DEMO_DIR = BASE_DIR / "beispieldaten"
DEFAULT_PORT = 8765


CONFIG_PATH = DATA_DIR / "konfiguration.json"


def scan_function(demo: bool, demo_dir: Path = DEMO_DIR, config_store: ConfigStore | None = None):
    if demo:
        return lambda: run_scan(Path(demo_dir) / "home" / ".claude", [Path(demo_dir) / "Projekte"],
                                managed_paths=[])
    store = config_store or ConfigStore(CONFIG_PATH)

    def scan():
        # Bei jedem Scan neu lesen – so wirken geänderte Ablageorte sofort.
        # Netzwerk-Ordner nur, wenn ihr Server ausdrücklich als vertrauenswürdig bestätigt ist.
        roots, global_dir = store.allowed_roots()
        return run_scan(Path(global_dir), [Path(r) for r in roots])
    return scan


def migrate_legacy_data(legacy: Path = LEGACY_DATA_DIR, target: Path = DATA_DIR) -> list[str]:
    """Übernimmt Daten aus dem früheren Ordner <Projekt>\\data nach %LOCALAPPDATA%.

    Grund: Im Projektordner sähen KI-Agenten und Git die gesammelten Inhalte
    aller Projekte. Verschoben werden Konfiguration, Bestätigungen, Änderungs-
    protokoll und Sicherungen; Zwischenstände (scan.json, demo) werden gelöscht.
    """
    legacy, target = Path(legacy), Path(target)
    # Mit abweichendem Datenordner (DASHBOARD_DATA_DIR, z. B. für Tests) nichts verschieben
    if target == DATA_DIR and os.environ.get("DASHBOARD_DATA_DIR"):
        return []
    if not legacy.is_dir() or os.path.normcase(str(legacy.resolve())) == os.path.normcase(str(target.resolve())):
        return []
    moved = []
    target.mkdir(parents=True, exist_ok=True)
    for name in ("konfiguration.json", "bestaetigungen.json", "aenderungen.json"):
        src, dst = legacy / name, target / name
        if src.is_file() and not dst.exists():
            shutil.move(str(src), str(dst))
            moved.append(name)
    old_backups, new_backups = legacy / "backups", target / "backups"
    if old_backups.is_dir():
        new_backups.mkdir(exist_ok=True)
        for f in old_backups.iterdir():
            if not (new_backups / f.name).exists():
                shutil.move(str(f), str(new_backups / f.name))
        if not any(old_backups.iterdir()):
            old_backups.rmdir()
        moved.append("backups")
        # Pfade der Sicherungen im Änderungsprotokoll anpassen, damit „Rückgängig“ weiter geht
        log = target / "aenderungen.json"
        if log.is_file():
            data = json.loads(log.read_text("utf-8"))
            for change in data.get("changes", []):
                for f in change.get("files", []):
                    old = Path(f.get("backup", ""))
                    if old.parent == old_backups:
                        f["backup"] = str(new_backups / old.name)
            log.write_text(json.dumps(data, indent=2, ensure_ascii=False), "utf-8")
    for leftover in ("scan.json", "scan.tmp"):
        (legacy / leftover).unlink(missing_ok=True)
    if (legacy / "demo").is_dir():
        shutil.rmtree(legacy / "demo", ignore_errors=True)
    if not any(legacy.iterdir()):
        legacy.rmdir()
    if moved:
        print(f"Daten übernommen nach {target}: {', '.join(moved)}")
    return moved


def prepare_demo_copy(data_dir: Path) -> Path:
    """Frische Kopie der Beispieldaten – Korrekturen im Demo-Modus verändern
    so nie die Originale in beispieldaten\\."""
    target = data_dir / "beispieldaten"
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(DEMO_DIR, target)
    return target


# --------------------------------------------------------------------------
# Textausgabe (Befehl "scan")
# --------------------------------------------------------------------------

STATUS_TEXT = {"clean": "OK – keine Unterschiede",
               "differences": "Unterschiede (nur Hinweise)",
               "conflict": "KONFLIKTE"}
LEVEL_TEXT = {"error": "FEHLER ", "warning": "Warnung", "info": "Hinweis"}


def count_rules(settings_list) -> dict:
    counts = {"allow": 0, "ask": 0, "deny": 0}
    for s in settings_list:
        perms = s.get("permissions") or {}
        for name in counts:
            counts[name] += len(perms.get(name, []))
    return counts


def fmt_counts(c: dict) -> str:
    return f"allow {c['allow']:>2} · ask {c['ask']:>2} · deny {c['deny']:>2}"


def print_findings(name: str, data: dict) -> None:
    c = data["counts"]
    print(f"{name}: {STATUS_TEXT[data['status']]} "
          f"({c['error']} Fehler, {c['warning']} Warnungen, {c['info']} Hinweise)")
    for x in data["findings"]:
        print(f"  [{LEVEL_TEXT[x['level']]}] {x['title']}: {x['message']}")
        if x.get("suggestion"):
            print(f"            → {x['suggestion']}")
    print()


def print_summary(result: dict, out_path: Path | None) -> None:
    g = result["global"]
    print(f"Scan vom {result['scanned_at']}")
    print()
    managed = result["managed"]["settings"]
    print(f"Managed Settings: {'vorhanden (' + str(len(managed)) + ')' if managed else 'keine'}")
    present = [s for s in g["settings"] if s.get("exists")]
    print(f"Global ({g['path']}):")
    print(f"  Settings: {len(present)} Datei(en) · {fmt_counts(count_rules(present))}")
    print(f"  Markdown: {len(g['markdown'])} Datei(en)")
    print()
    print(f"Projekte: {len(result['projects'])}")
    for p in result["projects"]:
        files = [s for s in p["settings"] if s.get("exists")]
        print(f"  - {p['relative']:<40} Settings {len(files)} · "
              f"{fmt_counts(count_rules(files))} · Markdown {len(p['markdown'])}")
    print()
    analysis = result["analysis"]
    print_findings("Global", analysis["global"])
    for p in result["projects"]:
        print_findings(p["relative"], analysis["projects"][p["path"]])
    md_errors = [i for i in result["issues"] if i["path"].lower().endswith(".md")]
    for i in md_errors:
        print(f"  [Hinweis] {i['where']}: {i['message']} ({i['path']})")
    if out_path:
        print(f"Ergebnis gespeichert: {out_path}")


# --------------------------------------------------------------------------
# Befehle
# --------------------------------------------------------------------------

def cmd_scan(args) -> int:
    migrate_legacy_data()
    result = scan_function(args.demo)()
    out = None
    if not args.demo:
        out = write_scan(result, args.out)
    print_summary(result, out)
    return 0


def cmd_serve(args) -> int:
    from server import DashboardApp, ScanState, create_server

    migrate_legacy_data()
    store = None
    if args.demo:
        data_dir = DATA_DIR / "demo"
        # Bei jedem Start frisch: Kopie, Bestätigungen und Protokoll zurücksetzen
        if data_dir.exists():
            shutil.rmtree(data_dir)
        state = ScanState(scan_function(True, prepare_demo_copy(data_dir)))
    else:
        data_dir = DATA_DIR
        store = ConfigStore(CONFIG_PATH)
        # Bewusst kein scan.json im Server-Betrieb: das Ergebnis bleibt nur im
        # Arbeitsspeicher, es gibt also keine Sammeldatei mit allen Inhalten.
        state = ScanState(scan_function(False, config_store=store))
        if store.load() is None:
            print("Noch nicht eingerichtet – im Browser die Ablageorte wählen.")
    print("Scanne …")
    state.rescan()
    app = DashboardApp(state, data_dir, demo=args.demo, config_store=store)

    try:
        httpd = create_server(app, args.port)
    except OSError as exc:
        print(f"Port {args.port} ist belegt ({exc}). Anderen Port wählen: --port 8766")
        return 1

    # Der Sitzungsschlüssel steht hinter „#“: dieser Teil wird nie an einen
    # Server gesendet und landet nicht in Protokollen.
    url = f"http://localhost:{args.port}/#t={app.token}"
    print(f"Dashboard läuft{' (Demo-Daten)' if args.demo else ''}.")
    print(f"Adresse (nur für dich, gilt bis zum Beenden): {url}")
    print(f"Eigene Daten: {data_dir}")
    print("Beenden mit Strg+C")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nDashboard beendet.")
    finally:
        httpd.server_close()
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Dashboard für Claude")
    parser.add_argument("--demo", action="store_true", help="Beispieldaten statt echter Konfiguration")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-browser", action="store_true", help="Browser nicht automatisch öffnen")
    sub = parser.add_subparsers(dest="command")
    scan = sub.add_parser("scan", help="Nur scannen und Ergebnis ausgeben")
    scan.add_argument("--out", type=Path, default=DATA_DIR / "scan.json",
                      help="Zieldatei (Standard: data\\scan.json)")
    sub.add_parser("serve", help="Dashboard im Browser starten (Standard)")
    args = parser.parse_args(argv)

    if args.command == "scan":
        return cmd_scan(args)
    return cmd_serve(args)


if __name__ == "__main__":
    sys.exit(main())
