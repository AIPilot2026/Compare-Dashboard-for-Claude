"""Tests für Netzwerk-/Cloud-Ordner und die zugehörigen Schutzmaßnahmen."""

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import scanner.scan as scan_mod
import scanner.userconfig as uc
from dashboard import DEMO_DIR, migrate_legacy_data, scan_function
from scanner import locations
from scanner.config import MAX_MD_BYTES
from scanner.fixes import FixError, FixManager
from scanner.locations import (LocationTimeout, classify, is_online_only, run_with_timeout,
                               unc_server)
from scanner.markdown import PROJECT_PATTERNS, collect_markdown
from scanner.scan import run_scan


class LocationTests(unittest.TestCase):
    def test_unc_server(self):
        self.assertEqual(unc_server(r"\\FileServer\Projekte\A"), "fileserver")
        self.assertEqual(unc_server(r"\\?\UNC\nas01\share"), "nas01")
        self.assertIsNone(unc_server(r"\\?\C:\lang\pfad"))
        self.assertIsNone(unc_server(r"C:\Projekte"))

    def test_classify(self):
        self.assertEqual(classify(r"\\fileserver\Projekte")["kind"], "network")
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(classify(tmp)["kind"], "local")
            cloud = Path(tmp) / "OneDrive - Firma"
            cloud.mkdir()
            with mock.patch.dict(os.environ, {"OneDriveCommercial": str(cloud)}):
                self.assertEqual(classify(cloud / "Projekte")["kind"], "cloud")
            self.assertEqual(classify(Path(tmp) / "Dropbox" / "x")["kind"], "cloud")

    def test_run_with_timeout(self):
        self.assertEqual(run_with_timeout(lambda: 42, 1), 42)
        with self.assertRaises(LocationTimeout):
            run_with_timeout(time.sleep, 0.2, 2)
        with self.assertRaises(ValueError):
            run_with_timeout(lambda: int("x"), 1)

    def test_online_only_detection(self):
        fake = SimpleNamespace(st_file_attributes=locations.FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS, st_mode=0o100644)
        with mock.patch("scanner.locations.os.lstat", return_value=fake):
            self.assertTrue(is_online_only(Path("x.md")))
        normal = SimpleNamespace(st_file_attributes=0x20, st_mode=0o100644)
        with mock.patch("scanner.locations.os.lstat", return_value=normal):
            self.assertFalse(is_online_only(Path("x.md")))


class MarkdownSafetyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.project = self.base / "Projekt"
        self.project.mkdir()
        (self.project / "CLAUDE.md").write_text("# ok\n", "utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_symlink_to_outside_is_skipped(self):
        secret = self.base / "geheim.md"
        secret.write_text("PRIVATER SCHLÜSSEL", "utf-8")
        try:
            os.symlink(secret, self.project / "link.md")
        except (OSError, NotImplementedError):
            self.skipTest("Symlinks auf diesem System nicht erlaubt")
        found = collect_markdown(self.project, PROJECT_PATTERNS, include_all=True)
        self.assertEqual([m["relative"] for m in found], ["CLAUDE.md"])
        self.assertNotIn("PRIVATER", json.dumps(found, ensure_ascii=False))

    def test_large_file_not_read(self):
        big = self.project / "gross.md"
        big.write_bytes(b"x" * (MAX_MD_BYTES + 1))
        found = {m["relative"]: m for m in collect_markdown(self.project, PROJECT_PATTERNS, include_all=True)}
        self.assertIn("zu groß", found["gross.md"]["skipped"])
        self.assertNotIn("content", found["gross.md"])

    def test_online_only_file_not_read(self):
        with mock.patch("scanner.markdown.is_online_only", side_effect=lambda p: p.name == "CLAUDE.md"):
            [entry] = collect_markdown(self.project, PROJECT_PATTERNS, include_all=True)
        self.assertIn("nur online", entry["skipped"])
        self.assertNotIn("content", entry)


class TrustTests(unittest.TestCase):
    """Server-Ordner nur nach ausdrücklicher Bestätigung (Schutz der Windows-Anmeldung)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.glob = Path(self.tmp.name) / ".claude"
        self.glob.mkdir()
        self.ok = mock.patch("scanner.userconfig._inspect_folder",
                             return_value={"ok": True, "subfolders": 2, "sample": ["A", "B"],
                                           "has_settings": False})
        self.inspect = self.ok.start()

    def tearDown(self):
        self.ok.stop()
        self.tmp.cleanup()

    @unittest.skipUnless(sys.platform == "win32", "\\server-Pfade gibt es nur unter Windows")
    def test_untrusted_server_is_never_touched(self):
        res = uc.check_folder(r"\\fileserver\Projekte")
        self.assertTrue(res["needs_trust"])
        self.inspect.assert_not_called()          # kein Zugriff auf den Server!

    @unittest.skipUnless(sys.platform == "win32", "\\server-Pfade gibt es nur unter Windows")
    def test_validate_requires_trust(self):
        data = {"project_roots": [r"\\fileserver\Projekte"], "global_dir": str(self.glob)}
        with self.assertRaises(uc.ConfigError) as ctx:
            uc.validate(data)
        self.assertIn("vertrauenswürdig", str(ctx.exception))
        cfg = uc.validate({**data, "trusted_servers": ["FileServer", "unbenutzt"]})
        self.assertEqual(cfg["trusted_servers"], ["fileserver"])

    def test_manipulated_config_file_is_ignored_for_untrusted_server(self):
        store = uc.ConfigStore(Path(self.tmp.name) / "konfiguration.json")
        store.path.write_text(json.dumps({"project_roots": [r"\\angreifer\falle", str(self.glob)],
                                          "global_dir": r"\\angreifer\claude",
                                          "trusted_servers": []}), "utf-8")
        roots, global_dir = store.allowed_roots()
        self.assertEqual(roots, [str(self.glob)])
        self.assertNotIn("angreifer", global_dir)

    def test_check_timeout(self):
        self.ok.stop()
        with mock.patch("scanner.userconfig._inspect_folder", side_effect=lambda p: time.sleep(2)), \
             mock.patch("scanner.userconfig.CHECK_TIMEOUT", 0.2):
            res = uc.check_folder(str(self.glob))
        self.ok.start()
        self.assertFalse(res["ok"])
        self.assertIn("antwortet nicht", res["message"])


class ScanResilienceTests(unittest.TestCase):
    def test_unreachable_and_hanging_roots_do_not_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "gut"
            (good / "Projekt").mkdir(parents=True)
            hanging = Path(tmp) / "haengt"
            hanging.mkdir()
            real = scan_mod.find_projects

            def slow(roots):
                if Path(roots[0]) == hanging:
                    time.sleep(3)
                return real(roots)

            with mock.patch("scanner.scan.find_projects", side_effect=slow), \
                 mock.patch("scanner.scan.ROOT_SCAN_TIMEOUT", 0.5):
                start = time.time()
                result = run_scan(Path(tmp) / "home", [good, hanging, Path(tmp) / "fehlt"], managed_paths=[])
            self.assertLess(time.time() - start, 2.5)
            status = {Path(r["path"]).name: r for r in result["sources"]["roots"]}
            self.assertTrue(status["gut"]["ok"])
            self.assertFalse(status["haengt"]["ok"])
            self.assertFalse(status["fehlt"]["ok"])
            self.assertEqual([p["name"] for p in result["projects"]], ["Projekt"])


class SharedFixTests(unittest.TestCase):
    def test_fix_on_network_file_needs_extra_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            demo = Path(tmp) / "b"
            shutil.copytree(DEMO_DIR, demo)
            scan = scan_function(True, demo)()
            webshop = next(p for p in scan["projects"] if p["name"] == "Webshop")
            f = next(x for x in scan["analysis"]["projects"][webshop["path"]]["findings"]
                     if x["rule_key"] == "Edit(.env*)")
            fm = FixManager(Path(tmp) / "data")
            net = {"kind": "network", "server": "fileserver", "label": "Netzwerkfreigabe \\\\fileserver"}
            with mock.patch("scanner.fixes.classify", return_value=net):
                prev = fm.preview(scan, f["fingerprint"])
                self.assertTrue(prev["shared"])
                confirmed = {x["path"]: x["after_sha"] for x in prev["files"]}
                with self.assertRaises(FixError):
                    fm.apply(scan, f["fingerprint"], confirmed)
                entry = fm.apply(scan, f["fingerprint"], confirmed, confirm_shared=True)
            self.assertEqual(len(entry["files"]), 1)


class MigrationTests(unittest.TestCase):
    def test_legacy_data_moved_and_backup_paths_rewritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            legacy, target = Path(tmp) / "projekt" / "data", Path(tmp) / "appdata"
            (legacy / "backups").mkdir(parents=True)
            (legacy / "backups" / "b1.json").write_text("{}", "utf-8")
            (legacy / "konfiguration.json").write_text("{}", "utf-8")
            (legacy / "scan.json").write_text("{\"alles\": 1}", "utf-8")
            (legacy / "aenderungen.json").write_text(json.dumps({"changes": [
                {"id": "x", "files": [{"path": "p", "backup": str(legacy / "backups" / "b1.json")}]}]}), "utf-8")
            moved = migrate_legacy_data(legacy, target)
            self.assertIn("backups", moved)
            self.assertFalse(legacy.exists())                         # Sammeldatei weg
            log = json.loads((target / "aenderungen.json").read_text("utf-8"))
            self.assertEqual(log["changes"][0]["files"][0]["backup"], str(target / "backups" / "b1.json"))
            self.assertTrue((target / "backups" / "b1.json").is_file())


if __name__ == "__main__":
    unittest.main()
