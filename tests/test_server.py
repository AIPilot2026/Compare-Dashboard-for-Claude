"""Tests für den lokalen Server (Phasen 3–6) – arbeitet auf einer Kopie der Beispieldaten."""

import gzip
import http.client
import json
import shutil
import tempfile
import threading
import unittest
from pathlib import Path

import os

from dashboard import DEMO_DIR, scan_function


def os_normcase(p) -> str:
    return os.path.normcase(os.path.normpath(str(p)))
from server import DashboardApp, ScanState, create_server


class ServerTests(unittest.TestCase):
    def setUp(self):
        # Windows kann Dateien beim Aufräumen kurz sperren – das ist kein Testfehler
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        base = Path(self.tmp.name)
        self.demo = base / "beispieldaten"
        shutil.copytree(DEMO_DIR, self.demo)
        state = ScanState(scan_function(True, self.demo))
        self.opened = []   # statt echte Programme zu starten
        self.app = DashboardApp(state, base / "data", demo=True, opener=self.opened.append)
        self.httpd = create_server(self.app, 0)            # Port 0 → freier Port
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        # Wie ein Browser: komprimierte Antworten annehmen
        h = {"Host": f"127.0.0.1:{self.port}", "X-Dashboard-Token": self.app.token,
             "Accept-Encoding": "gzip"}
        if method == "POST":
            h.update({"X-Dashboard": "1", "Content-Type": "application/json"})
        h.update(headers or {})
        payload = json.dumps(body).encode("utf-8") if body is not None else None
        conn.request(method, path, body=payload, headers=h)
        res = conn.getresponse()
        data = res.read()
        conn.close()
        if res.getheader("Content-Encoding") == "gzip":
            data = gzip.decompress(data)
        try:
            return res.status, json.loads(data)
        except json.JSONDecodeError:
            return res.status, data

    def project(self, scan, name):
        p = next(p for p in scan["projects"] if p["name"] == name)
        return p, scan["analysis"]["projects"][p["path"]]

    # --- Grundfunktionen -------------------------------------------------------
    def test_index_page(self):
        status, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("Dashboard für Claude".encode("utf-8"), body)

    def test_api_scan(self):
        status, data = self.request("GET", "/api/scan")
        self.assertEqual(status, 200)
        self.assertTrue(data["demo"])
        self.assertEqual(data["acks"], {})
        names = sorted(p["name"] for p in data["projects"])
        self.assertEqual(names, ["Altprojekt", "Blog", "Notizen", "Webshop"])
        self.assertEqual(self.project(data, "Webshop")[1]["status"], "conflict")

    def test_api_version_matches_ui(self):
        import re
        from server import API_VERSION
        _, data = self.request("GET", "/api/scan")
        self.assertEqual(data["api_version"], API_VERSION)
        app_js = (Path(__file__).resolve().parent.parent / "ui" / "app.js").read_text("utf-8")
        required = int(re.search(r"REQUIRED_API_VERSION = (\d+)", app_js).group(1))
        self.assertEqual(required, API_VERSION)

    def test_ui_files_not_cached_blindly(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        conn.request("GET", "/app.js", headers={"Host": f"127.0.0.1:{self.port}", "Accept-Encoding": "gzip"})
        res = conn.getresponse()
        res.read()
        conn.close()
        self.assertEqual(res.getheader("Cache-Control"), "no-cache")

    def test_only_listed_ui_files_are_served(self):
        for path in ["/app.js", "/markdown.js", "/style.css", "/index.html", "/"]:
            status, body = self.request("GET", path, headers={"X-Dashboard-Token": ""})
            self.assertEqual(status, 200, path)
            self.assertGreater(len(body), 100, path)
        for path in ["/../server.py", "/%2e%2e/server.py", "/ui/", "/tests/test_server.py",
                     "/favicon.ico", "/app.js.bak", "/.claude/launch.json"]:
            status, _ = self.request("GET", path, headers={"X-Dashboard-Token": ""})
            self.assertEqual(status, 404, path)

    def test_large_ui_file_arrives_completely_and_compressed(self):
        expected = (Path(__file__).resolve().parent.parent / "ui" / "app.js").read_bytes()
        for _ in range(5):
            status, body = self.request("GET", "/app.js", headers={"X-Dashboard-Token": ""})
            self.assertEqual(status, 200)
            self.assertEqual(body, expected)
        # Komprimiert deutlich unter 64 KB (Grenze, ab der lokale Übertragungen hängen können)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        conn.request("GET", "/app.js", headers={"Host": f"127.0.0.1:{self.port}", "Accept-Encoding": "gzip"})
        res = conn.getresponse()
        raw = res.read()
        conn.close()
        self.assertEqual(res.getheader("Content-Encoding"), "gzip")
        self.assertLess(len(raw), 64 * 1024)

    def test_uncompressed_when_client_cannot_decompress(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        conn.request("GET", "/style.css", headers={"Host": f"127.0.0.1:{self.port}"})
        res = conn.getresponse()
        res.read()
        conn.close()
        self.assertIsNone(res.getheader("Content-Encoding"))

    def test_reject_sent_with_old_style_flag_is_never_accepted(self):
        _, scan = self.request("GET", "/api/scan")
        fp = self.project(scan, "Webshop")[1]["findings"][0]["fingerprint"]
        _, data = self.request("POST", "/api/ack", {"fingerprints": [fp], "decision": "rejected",
                                                    "acknowledged": False})
        self.assertEqual(data["acks"][fp]["decision"], "rejected")

    # --- Dateien öffnen ------------------------------------------------------------
    def test_open_known_file_and_folder(self):
        _, scan = self.request("GET", "/api/scan")
        webshop = self.project(scan, "Webshop")[0]
        settings = webshop["settings"][0]["path"]
        status, _ = self.request("POST", "/api/open", {"path": settings})
        self.assertEqual(status, 200)
        status, _ = self.request("POST", "/api/open", {"path": webshop["path"]})
        self.assertEqual(status, 200)
        self.assertEqual(self.opened, [settings, webshop["path"]])

    def test_open_refuses_paths_outside_scan(self):
        for path in ["C:\\Windows\\System32\\calc.exe", str(self.demo / ".." / "x.json"), ""]:
            status, data = self.request("POST", "/api/open", {"path": path})
            self.assertEqual(status, 409, path)
        self.assertEqual(self.opened, [])

    def test_open_refuses_missing_settings_file(self):
        _, scan = self.request("GET", "/api/scan")
        notizen = self.project(scan, "Notizen")[0]
        missing = notizen["settings"][0]["path"]          # Notizen hat keine settings.json
        status, data = self.request("POST", "/api/open", {"path": missing})
        self.assertEqual(status, 409)
        self.assertIn("Nicht vorhanden", data["error"])
        self.assertEqual(self.opened, [])

    def test_open_requires_dashboard_header(self):
        _, scan = self.request("GET", "/api/scan")
        path = self.project(scan, "Webshop")[0]["path"]
        status, _ = self.request("POST", "/api/open", {"path": path}, {"X-Dashboard": ""})
        self.assertEqual(status, 403)
        self.assertEqual(self.opened, [])

    def test_second_server_cannot_share_the_port(self):
        # Sonst landen Anfragen mal beim alten, mal beim neuen Dashboard („Zugang geschützt“)
        with self.assertRaises(OSError):
            create_server(self.app, self.port)

    def test_rescan(self):
        status, data = self.request("POST", "/api/rescan", {})
        self.assertEqual(status, 200)
        self.assertIn("analysis", data)

    # --- Sicherheit --------------------------------------------------------------
    def test_foreign_host_rejected(self):
        status, _ = self.request("GET", "/api/scan", headers={"Host": "evil.example:80"})
        self.assertEqual(status, 403)

    def test_foreign_origin_rejected(self):
        status, _ = self.request("POST", "/api/rescan", {}, {"Origin": "https://evil.example"})
        self.assertEqual(status, 403)

    def test_post_without_dashboard_header_rejected(self):
        status, _ = self.request("POST", "/api/rescan", {}, {"X-Dashboard": ""})
        self.assertEqual(status, 403)

    def test_api_requires_session_token(self):
        for method, path, body in [("GET", "/api/scan", None), ("GET", "/api/changes", None),
                                   ("POST", "/api/rescan", {}), ("POST", "/api/open", {"path": str(self.demo)})]:
            for token in ("", "falsch", self.app.token[:-1] + "x"):
                status, data = self.request(method, path, body, {"X-Dashboard-Token": token})
                self.assertEqual(status, 401, (method, path, token))
                self.assertEqual(data["code"], "token")
        self.assertEqual(self.opened, [])

    def test_ui_files_load_without_token(self):
        # Die Oberfläche selbst enthält keine Daten – sie darf ohne Schlüssel geladen werden
        status, _ = self.request("GET", "/", headers={"X-Dashboard-Token": ""})
        self.assertEqual(status, 200)

    def test_token_differs_per_start(self):
        other = DashboardApp(self.app.state, Path(self.tmp.name) / "data2", demo=True)
        self.assertNotEqual(other.token, self.app.token)
        self.assertGreaterEqual(len(self.app.token), 40)

    def test_open_refuses_other_file_types(self):
        exe = self.demo / "Projekte" / "Webshop" / "tool.cmd"
        exe.write_text("echo boese", "utf-8")
        # selbst wenn der Pfad (z. B. durch Manipulation) in der Liste stünde
        self.app.openable_paths = lambda: {os_normcase(exe)}
        status, data = self.request("POST", "/api/open", {"path": str(exe)})
        self.assertEqual(status, 409)
        self.assertIn("Dateityp", data["error"])
        self.assertEqual(self.opened, [])

    def test_unknown_api(self):
        status, _ = self.request("GET", "/api/gibtsnicht")
        self.assertEqual(status, 404)

    # --- Phase 4 -----------------------------------------------------------------
    def test_ack_and_unack(self):
        _, scan = self.request("GET", "/api/scan")
        fp = self.project(scan, "Webshop")[1]["findings"][0]["fingerprint"]
        status, data = self.request("POST", "/api/ack", {"fingerprints": [fp], "acknowledged": True})
        self.assertEqual(status, 200)
        self.assertIn(fp, data["acks"])
        self.assertEqual(data["acks"][fp]["scope"], self.project(scan, "Webshop")[0]["path"])
        # gespeichert und nach Neustart vorhanden
        saved = json.loads((Path(self.tmp.name) / "data" / "bestaetigungen.json").read_text("utf-8"))
        self.assertIn(fp, saved["acknowledged"])
        _, data = self.request("POST", "/api/ack", {"fingerprints": [fp], "acknowledged": False})
        self.assertNotIn(fp, data["acks"])

    def test_reject_then_accept(self):
        _, scan = self.request("GET", "/api/scan")
        fp = self.project(scan, "Webshop")[1]["findings"][0]["fingerprint"]
        status, data = self.request("POST", "/api/ack", {"fingerprints": [fp], "decision": "rejected"})
        self.assertEqual(status, 200)
        self.assertEqual(data["acks"][fp]["decision"], "rejected")
        _, scan = self.request("GET", "/api/scan")                 # bleibt nach Neuladen erhalten
        self.assertEqual(scan["acks"][fp]["decision"], "rejected")
        _, data = self.request("POST", "/api/ack", {"fingerprints": [fp], "decision": "accepted"})
        self.assertEqual(data["acks"][fp]["decision"], "accepted")
        _, data = self.request("POST", "/api/ack", {"fingerprints": [fp], "decision": None})
        self.assertNotIn(fp, data["acks"])

    def test_invalid_decision(self):
        _, scan = self.request("GET", "/api/scan")
        fp = self.project(scan, "Webshop")[1]["findings"][0]["fingerprint"]
        status, _ = self.request("POST", "/api/ack", {"fingerprints": [fp], "decision": "vielleicht"})
        self.assertEqual(status, 409)

    def test_ack_unknown_fingerprint(self):
        status, data = self.request("POST", "/api/ack", {"fingerprints": ["gibtsnicht"]})
        self.assertEqual(status, 409)
        self.assertIn("nicht gefunden", data["error"])

    def test_changed_rule_invalidates_ack(self):
        _, scan = self.request("GET", "/api/scan")
        webshop, analysis = self.project(scan, "Webshop")
        f = next(x for x in analysis["findings"] if x["rule_key"] == "Edit(docs/**)")
        self.request("POST", "/api/ack", {"fingerprints": [f["fingerprint"]]})
        # Regel im Projekt ändern: docs/** → docs/*.md
        path = Path(webshop["path"]) / ".claude" / "settings.json"
        data = json.loads(path.read_text("utf-8"))
        data["permissions"]["allow"] = [r if r != "Edit(docs/**)" else "Edit(docs/*.md)"
                                        for r in data["permissions"]["allow"]]
        path.write_text(json.dumps(data), "utf-8")
        _, scan = self.request("POST", "/api/rescan", {})
        new = self.project(scan, "Webshop")[1]["findings"]
        fps = {x["fingerprint"] for x in new}
        self.assertNotIn(f["fingerprint"], fps)          # alter Befund weg …
        self.assertTrue(all(fp not in scan["acks"] or fp != f["fingerprint"] for fp in fps))
        neu = next(x for x in new if x["rule_key"] == "Edit(docs/*.md)")
        self.assertNotIn(neu["fingerprint"], scan["acks"])  # … neuer ist offen

    # --- Phase 5 -----------------------------------------------------------------
    def test_markdown_diff(self):
        _, scan = self.request("GET", "/api/scan")
        a = scan["global"]["markdown"][0]["path"]
        b = next(m["path"] for p in scan["projects"] if p["name"] == "Altprojekt" for m in p["markdown"])
        status, data = self.request("POST", "/api/diff", {"a": a, "b": b})
        self.assertEqual(status, 200)
        self.assertGreater(data["added"], 0)
        self.assertGreater(data["removed"], 0)
        self.assertTrue(any(l["type"] == " " and "Deutsch" in l["text"] for l in data["lines"]))

    def test_settings_diff_global_vs_project_masks_secrets(self):
        _, scan = self.request("GET", "/api/scan")
        glob = scan["global"]["settings"][0]["path"]
        webshop = self.project(scan, "Webshop")[0]
        proj = webshop["settings"][0]["path"]
        # geheimen Wert ins Projekt schreiben – darf im Vergleich nicht erscheinen
        data = json.loads(Path(proj).read_text("utf-8"))
        data["env"] = {"API_TOKEN": "streng-geheim"}
        Path(proj).write_text(json.dumps(data), "utf-8")
        status, diff = self.request("POST", "/api/diff", {"a": glob, "b": proj})
        self.assertEqual(status, 200)
        text = "\n".join(l["text"] for l in diff["lines"])
        self.assertNotIn("streng-geheim", text)
        self.assertIn('"API_TOKEN": "***"', text)
        added = [l["text"].strip() for l in diff["lines"] if l["type"] == "+"]
        self.assertIn('"Edit(docs/**)"', added)

    def test_settings_diff_with_comments_file(self):
        _, scan = self.request("GET", "/api/scan")
        alt = self.project(scan, "Altprojekt")[0]["settings"][0]["path"]   # enthält // Kommentare
        glob = scan["global"]["settings"][0]["path"]
        status, diff = self.request("POST", "/api/diff", {"a": glob, "b": alt})
        self.assertEqual(status, 200)
        self.assertFalse(any("//" in l["text"] for l in diff["lines"]))

    def test_diff_rejects_missing_settings_file(self):
        _, scan = self.request("GET", "/api/scan")
        missing = self.project(scan, "Notizen")[0]["settings"][0]["path"]
        glob = scan["global"]["settings"][0]["path"]
        status, _ = self.request("POST", "/api/diff", {"a": glob, "b": missing})
        self.assertEqual(status, 409)

    def test_diff_rejects_foreign_paths(self):
        status, _ = self.request("POST", "/api/diff", {"a": "C:\\Windows\\win.ini", "b": "C:\\x.md"})
        self.assertEqual(status, 409)

    # --- Phase 6 -----------------------------------------------------------------
    def fix_finding(self, scan, project, rule_key, type_):
        analysis = self.project(scan, project)[1]
        return next(f for f in analysis["findings"] if f["rule_key"] == rule_key and f["type"] == type_)

    def test_fix_preview_apply_undo(self):
        _, scan = self.request("GET", "/api/scan")
        f = self.fix_finding(scan, "Webshop", "Edit(.env*)", "contradiction")
        self.assertIsNotNone(f["fix"])
        path = Path(f["fix"]["ops"][0]["path"])
        original = path.read_bytes()

        status, preview = self.request("POST", "/api/fix/preview", {"fingerprint": f["fingerprint"]})
        self.assertEqual(status, 200)
        [file] = preview["files"]
        self.assertTrue(any(l["type"] == "-" and "Edit(.env*)" in l["text"] for l in file["diff"]))
        self.assertEqual(path.read_bytes(), original)          # Vorschau schreibt nichts

        # ohne passende Bestätigung wird nichts geschrieben
        status, data = self.request("POST", "/api/fix/apply",
                                    {"fingerprint": f["fingerprint"], "confirmed": {}})
        self.assertEqual(status, 409)
        self.assertEqual(path.read_bytes(), original)

        status, data = self.request("POST", "/api/fix/apply", {
            "fingerprint": f["fingerprint"], "confirmed": {file["path"]: file["after_sha"]}})
        self.assertEqual(status, 200)
        self.assertNotIn("Edit(.env*)", path.read_text("utf-8"))
        backup = Path(data["change"]["files"][0]["backup"])
        self.assertEqual(backup.read_bytes(), original)
        fps = {x["fingerprint"] for x in self.project(data["scan"], "Webshop")[1]["findings"]}
        self.assertNotIn(f["fingerprint"], fps)                 # Widerspruch behoben

        _, changes = self.request("GET", "/api/changes")
        self.assertEqual(len(changes["changes"]), 1)

        status, data = self.request("POST", "/api/undo", {"id": data["change"]["id"]})
        self.assertEqual(status, 200)
        self.assertEqual(path.read_bytes(), original)
        status, data = self.request("POST", "/api/undo", {"id": data["change"]["id"]})
        self.assertEqual(status, 409)                           # nicht doppelt

    def test_fix_refused_when_file_changed_since_scan(self):
        _, scan = self.request("GET", "/api/scan")
        f = self.fix_finding(scan, "Webshop", "Edit(.env*)", "contradiction")
        path = Path(f["fix"]["ops"][0]["path"])
        path.write_text(path.read_text("utf-8") + "\n", "utf-8")
        status, data = self.request("POST", "/api/fix/preview", {"fingerprint": f["fingerprint"]})
        self.assertEqual(status, 409)
        self.assertIn("geändert", data["error"])

    def test_undo_refused_when_file_changed_after_fix(self):
        _, scan = self.request("GET", "/api/scan")
        f = self.fix_finding(scan, "Webshop", "Bash(git *)", "contradiction")
        _, preview = self.request("POST", "/api/fix/preview", {"fingerprint": f["fingerprint"]})
        file = preview["files"][0]
        _, data = self.request("POST", "/api/fix/apply", {
            "fingerprint": f["fingerprint"], "confirmed": {file["path"]: file["after_sha"]}})
        Path(file["path"]).write_text("{}\n", "utf-8")
        status, res = self.request("POST", "/api/undo", {"id": data["change"]["id"]})
        self.assertEqual(status, 409)
        self.assertEqual(Path(file["path"]).read_text("utf-8"), "{}\n")

    def test_syntax_fixes_in_altprojekt(self):
        _, scan = self.request("GET", "/api/scan")
        analysis = self.project(scan, "Altprojekt")[1]
        rule = next(f for f in analysis["findings"]
                    if f["type"] == "syntax" and f["involved"][0]["raw"] == "Edit src/**")
        self.assertEqual(rule["fix"]["ops"][0]["new"], "Edit(src/**)")
        _, preview = self.request("POST", "/api/fix/preview", {"fingerprint": rule["fingerprint"]})
        file = preview["files"][0]
        status, data = self.request("POST", "/api/fix/apply", {
            "fingerprint": rule["fingerprint"], "confirmed": {file["path"]: file["after_sha"]}})
        self.assertEqual(status, 200)
        written = json.loads(Path(file["path"]).read_text("utf-8"))   # jetzt gültiges JSON
        self.assertIn("Edit(src/**)", written["permissions"]["allow"])
        types = {f["type"] for f in self.project(data["scan"], "Altprojekt")[1]["findings"]
                 if f["level"] == "error"}
        self.assertNotIn("syntax", types)                      # JSON-Fehler gleich mit behoben

    def test_global_and_inherited_rules_never_fixed_from_project(self):
        _, scan = self.request("GET", "/api/scan")
        for p in scan["projects"]:
            for f in scan["analysis"]["projects"][p["path"]]["findings"]:
                for op in (f.get("fix") or {}).get("ops", []):
                    self.assertTrue(op["path"].startswith(p["path"]), op)

    # --- Phase 7 -----------------------------------------------------------------
    def test_mcp_servers_and_findings(self):
        _, scan = self.request("GET", "/api/scan")
        self.assertEqual([m["name"] for m in scan["global"]["mcp"]], ["github"])
        webshop, analysis = self.project(scan, "Webshop")
        servers = {m["name"]: m for m in webshop["mcp"]}
        self.assertEqual(servers["datenbank"]["config"]["env"], {"DB_PASSWORD": "***"})
        self.assertIn("--api-key=***", servers["datenbank"]["target"])
        self.assertNotIn("geheim", json.dumps(webshop["mcp"]))
        levels = {f["rule_key"]: f["level"] for f in analysis["findings"] if f["type"] == "mcp"}
        self.assertEqual(levels, {"mcp:github": "warning", "mcp:datenbank": "info"})

    def test_hooks_difference_is_warning(self):
        _, scan = self.request("GET", "/api/scan")
        analysis = self.project(scan, "Blog")[1]
        hooks = [f for f in analysis["findings"] if f["rule_key"] == "hooks"]
        self.assertEqual([f["level"] for f in hooks], ["warning"])


if __name__ == "__main__":
    unittest.main()
