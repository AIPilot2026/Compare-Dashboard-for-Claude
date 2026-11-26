"""Tests für frei wählbare Ablageorte (Ersteinrichtung)."""

import gzip
import http.client
import json
import os
import tempfile
import threading
import unittest
from unittest import mock
from pathlib import Path

from dashboard import scan_function
from scanner.userconfig import ConfigError, ConfigStore, check_folder, validate
from server import DashboardApp, ScanState, create_server


def make_tree(base: Path) -> dict:
    """Zwei Projekt-Wurzeln und ein globaler Ordner."""
    a = base / "ArbeitProjekte"
    b = base / "PrivatProjekte"
    g = base / "home" / ".claude"
    for p in (a / "Alpha", a / "Beta", b / "Gamma", g):
        p.mkdir(parents=True)
    (g / "settings.json").write_text('{"permissions": {"deny": ["WebFetch"]}}', "utf-8")
    (a / "Alpha" / ".claude").mkdir()
    (a / "Alpha" / ".claude" / "settings.json").write_text('{"permissions": {"allow": ["WebFetch"]}}', "utf-8")
    return {"a": a, "b": b, "g": g}


class ValidateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = make_tree(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def test_valid_and_deduplicated(self):
        cfg = validate({"project_roots": [str(self.t["a"]), str(self.t["a"]) + os.sep, "  ", str(self.t["b"])],
                        "global_dir": str(self.t["g"])})
        self.assertEqual(cfg["project_roots"], [str(self.t["a"]), str(self.t["b"])])
        self.assertEqual(cfg["global_dir"], str(self.t["g"]))

    def test_errors(self):
        cases = [
            ({"project_roots": []}, "mindestens"),
            ({"project_roots": ["relativ\\ordner"]}, "vollständigen Pfad"),
            ({"project_roots": [str(self.t["a"] / "gibtsnicht")]}, "nicht gefunden"),
            ({"project_roots": [str(self.t["g"] / "settings.json")]}, "Datei"),
            ({"project_roots": [str(self.t["a"]), str(self.t["a"] / "Alpha")]}, "liegt bereits"),
            ({"project_roots": [str(self.t["a"])], "global_dir": str(self.t["a"] / "x")}, "Globaler"),
        ]
        for data, text in cases:
            with self.assertRaises(ConfigError, msg=str(data)) as ctx:
                validate(data)
            self.assertIn(text, str(ctx.exception))

    def test_check_folder_preview(self):
        res = check_folder(str(self.t["a"]))
        self.assertTrue(res["ok"])
        self.assertEqual(res["sample"], ["Alpha", "Beta"])
        self.assertTrue(check_folder(str(self.t["g"]))["has_settings"])

    def test_store_roundtrip_and_missing(self):
        store = ConfigStore(Path(self.tmp.name) / "data" / "konfiguration.json")
        self.assertIsNone(store.load())
        store.save({"project_roots": [str(self.t["b"])], "global_dir": str(self.t["g"])})
        self.assertEqual(ConfigStore(store.path).load()["project_roots"], [str(self.t["b"])])


class ConfigApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        base = Path(self.tmp.name)
        self.t = make_tree(base)
        self.store = ConfigStore(base / "data" / "konfiguration.json")
        self.picked = []

        def fake_picker(initial, title):
            self.picked.append((initial, title))
            return str(self.t["b"])

        # Vorschläge für die Ersteinrichtung auf die Testordner umbiegen – sonst würde
        # der Test die echten Ordner des Rechners scannen (langsam und nicht reproduzierbar).
        defaults = {"project_roots": [str(self.t["a"])], "global_dir": str(self.t["g"])}
        for target in ("scanner.userconfig.default_config", "server.default_config"):
            patcher = mock.patch(target, return_value=dict(defaults))
            patcher.start()
            self.addCleanup(patcher.stop)

        state = ScanState(scan_function(False, config_store=self.store))
        self.app = DashboardApp(state, base / "data", config_store=self.store, picker=fake_picker,
                                opener=lambda p: None)
        self.httpd = create_server(self.app, 0)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    def post(self, path, body):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        conn.request("POST", path, body=json.dumps(body).encode("utf-8"),
                     headers={"Host": f"127.0.0.1:{self.port}", "X-Dashboard": "1",
                              "X-Dashboard-Token": self.app.token, "Accept-Encoding": "gzip",
                              "Content-Type": "application/json"})
        res = conn.getresponse()
        raw = res.read()
        data = json.loads(gzip.decompress(raw) if res.getheader("Content-Encoding") == "gzip" else raw)
        conn.close()
        return res.status, data

    def get_scan(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        conn.request("GET", "/api/scan", headers={"Host": f"127.0.0.1:{self.port}",
                                                  "X-Dashboard-Token": self.app.token,
                                                  "Accept-Encoding": "gzip"})
        res = conn.getresponse()
        raw = res.read()
        data = json.loads(gzip.decompress(raw) if res.getheader("Content-Encoding") == "gzip" else raw)
        conn.close()
        return data

    def test_first_run_needs_setup(self):
        scan = self.get_scan()
        cfg = scan["config"]
        self.assertTrue(cfg["needs_setup"])
        self.assertTrue(cfg["editable"])
        # Vorschlag wird bis zum Speichern schon gescannt – hier nur die Testordner
        self.assertEqual(sorted(p["name"] for p in scan["projects"]), ["Alpha", "Beta"])

    def test_save_config_rescans_new_roots(self):
        status, scan = self.post("/api/config", {"project_roots": [str(self.t["a"]), str(self.t["b"])],
                                                 "global_dir": str(self.t["g"])})
        self.assertEqual(status, 200)
        self.assertFalse(scan["config"]["needs_setup"])
        self.assertEqual(sorted(p["name"] for p in scan["projects"]), ["Alpha", "Beta", "Gamma"])
        alpha = next(p for p in scan["projects"] if p["name"] == "Alpha")
        types = {f["type"] for f in scan["analysis"]["projects"][alpha["path"]]["findings"]}
        self.assertIn("contradiction", types)          # global deny vs. Projekt allow WebFetch
        self.assertTrue(self.store.path.is_file())

        # später ändern: nur noch der zweite Ordner
        status, scan = self.post("/api/config", {"project_roots": [str(self.t["b"])],
                                                 "global_dir": str(self.t["g"])})
        self.assertEqual([p["name"] for p in scan["projects"]], ["Gamma"])

    def test_invalid_config_is_not_saved(self):
        status, data = self.post("/api/config", {"project_roots": [str(self.t["a"] / "fehlt")]})
        self.assertEqual(status, 409)
        self.assertIn("nicht gefunden", data["error"])
        self.assertFalse(self.store.path.exists())

    def test_check_and_pick_folder(self):
        status, res = self.post("/api/check-folder", {"path": str(self.t["a"])})
        self.assertEqual((status, res["subfolders"]), (200, 2))
        status, res = self.post("/api/pick-folder", {"initial": str(self.t["a"]), "title": "Test"})
        self.assertEqual(res["path"], str(self.t["b"]))
        self.assertTrue(res["check"]["ok"])
        self.assertEqual(self.picked, [(str(self.t["a"]), "Test")])

    def test_demo_mode_not_editable(self):
        demo_app = DashboardApp(self.app.state, Path(self.tmp.name) / "demo", demo=True)
        self.assertFalse(demo_app.config_info()["editable"])
        from scanner.fixes import FixError
        with self.assertRaises(FixError):
            demo_app.set_config({"project_roots": [str(self.t["a"])]})


if __name__ == "__main__":
    unittest.main()
