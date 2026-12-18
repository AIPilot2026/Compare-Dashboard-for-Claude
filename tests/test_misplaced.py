"""Tests: Settings-Dateien an falscher Stelle oder mit falschem Namen werden gemeldet."""

import json
import tempfile
import unittest
from pathlib import Path

from scanner.analysis import misplaced_findings
from scanner.misplaced import describe, find_misplaced
from tests import test_server   # Modul-Import, damit dessen Tests nicht doppelt laufen

HOOK = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo fertig"}]}]}}


class MisplacedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.project = Path(self.tmp.name) / "Projekt"
        (self.project / ".claude").mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, data):
        path = self.project / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data), "utf-8")
        return path

    def found(self):
        return {m["relative"]: m for m in find_misplaced(self.project)}

    def test_correct_files_are_not_reported(self):
        self.write(".claude/settings.json", HOOK)
        self.write(".claude/settings.local.json", HOOK)
        self.assertEqual(self.found(), {})

    def test_settings_in_project_root_is_warning(self):
        self.write("settings.json", HOOK)
        m = self.found()["settings.json"]
        self.assertEqual((m["kind"], m["hooks"]), ("root", 1))
        level, title, message, suggestion = describe(m)
        self.assertEqual(level, "warning")
        self.assertIn("nicht gelesen", message)
        self.assertIn("1 Hook", message)
        self.assertIn("Richtig ablegen", suggestion)

    def test_foreign_settings_json_in_root_is_ignored(self):
        # z. B. Einstellungen eines ganz anderen Programms
        self.write("settings.json", {"fontSize": 12, "theme": "dark"})
        self.assertEqual(self.found(), {})

    def test_folder_without_dot_and_nested_folder(self):
        self.write("claude/settings.json", HOOK)
        self.write(".claude/.claude/settings.local.json", {"model": "opus"})
        found = self.found()
        self.assertEqual(found["claude/settings.json"]["kind"], "folder")
        nested = found[".claude/.claude/settings.local.json"]
        self.assertEqual((nested["kind"], nested["expected_relative"]), ("nested", ".claude/settings.local.json"))

    def test_wrong_name_inside_claude(self):
        self.write(".claude/settings.js", HOOK)
        m = self.found()[".claude/settings.js"]
        self.assertEqual(describe(m)[0], "warning")                    # richtige Datei fehlt
        self.write(".claude/settings.json", {})
        m = self.found()[".claude/settings.js"]
        level, title, _, suggestion = describe(m)
        self.assertEqual(level, "info")                               # wohl eine Sicherung
        self.assertIn("Sicherungskopie", suggestion)

    def test_unreadable_and_unrelated_files(self):
        self.write(".claude/settings.json.bak", "{kaputt")
        self.write(".claude/agents.json", {"x": 1})                    # kein Settings-Name
        found = self.found()
        self.assertEqual(list(found), [".claude/settings.json.bak"])
        self.assertFalse(found[".claude/settings.json.bak"]["readable"])

    def test_findings_have_fingerprint_and_path(self):
        path = self.write("settings.json", HOOK)
        project = {"path": str(self.project), "misplaced": find_misplaced(self.project)}
        [f] = misplaced_findings(project)
        self.assertEqual(f["type"], "misplaced")
        self.assertEqual(f["involved"][0]["path"], str(path))
        self.assertEqual(len(f["fingerprint"]), 64)


class MisplacedServerTests(unittest.TestCase):
    setUp = test_server.ServerTests.setUp
    tearDown = test_server.ServerTests.tearDown
    request = test_server.ServerTests.request
    project = test_server.ServerTests.project

    def test_demo_project_reports_root_settings_and_file_opens(self):
        _, scan = self.request("GET", "/api/scan")
        notizen, analysis = self.project(scan, "Notizen")
        [f] = [x for x in analysis["findings"] if x["type"] == "misplaced"]
        self.assertEqual((f["level"], f["involved"][0]["raw"]), ("warning", "settings.json"))
        self.assertEqual(analysis["status"], "conflict")
        status, _ = self.request("POST", "/api/open", {"path": f["involved"][0]["path"]})
        self.assertEqual(status, 200)

        # in den richtigen Ordner verschoben → nach dem Neu-Scannen kein Befund mehr
        src = Path(f["involved"][0]["path"])
        (src.parent / ".claude").mkdir()
        src.rename(src.parent / ".claude" / "settings.json")
        _, scan = self.request("POST", "/api/rescan", {})
        notizen, analysis = self.project(scan, "Notizen")
        self.assertFalse([x for x in analysis["findings"] if x["type"] == "misplaced"])
        self.assertEqual(len(notizen["settings"][0]["hooks"]), 1)


if __name__ == "__main__":
    unittest.main()
