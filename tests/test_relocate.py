"""Tests: Falsch abgelegte Settings-Datei „Richtig ablegen“ (verschieben, ggf. vorhandene umbenennen)."""

import json
import unittest
from pathlib import Path

from tests import test_server   # Modul-Import, damit dessen Tests nicht doppelt laufen

HOOK = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo fertig"}]}]}}


class RelocateServerTests(unittest.TestCase):
    setUp = test_server.ServerTests.setUp
    tearDown = test_server.ServerTests.tearDown
    request = test_server.ServerTests.request

    def notizen(self):
        _, scan = self.request("POST", "/api/rescan", {})
        return next(p for p in scan["projects"] if p["relative"] == "Notizen")

    def preview(self, project, relative="settings.json"):
        status, plan = self.request("POST", "/api/relocate/preview",
                                    {"project": project["path"], "relative": relative})
        self.assertEqual(status, 200, plan)
        return plan

    def apply(self, project, plan, relative="settings.json"):
        return self.request("POST", "/api/relocate/apply", {
            "project": project["path"], "relative": relative,
            "confirmed": {"source_sha": plan["source_sha"], "existing": plan["existing"],
                          "existing_sha": plan["existing_sha"]}})

    def test_move_into_claude_folder_and_undo(self):
        p = self.notizen()
        root = Path(p["path"])
        original = (root / "settings.json").read_bytes()
        plan = self.preview(p)
        self.assertFalse(plan["existing"])
        self.assertEqual(plan["target_relative"], ".claude/settings.json")

        status, data = self.apply(p, plan)
        self.assertEqual(status, 200, data)
        self.assertFalse((root / "settings.json").exists())
        self.assertEqual((root / ".claude" / "settings.json").read_bytes(), original)
        project = next(x for x in data["scan"]["projects"] if x["relative"] == "Notizen")
        self.assertEqual(project["misplaced"], [])                        # Warnung ist weg
        self.assertEqual(len(project["settings"][0]["hooks"]), 1)         # Hook wird jetzt gelesen

        status, _ = self.request("POST", "/api/undo", {"id": data["change"]["id"]})
        self.assertEqual(status, 200)
        self.assertEqual((root / "settings.json").read_bytes(), original)
        self.assertFalse((root / ".claude").exists())                     # vom Dashboard angelegt → wieder weg

    def test_existing_target_is_renamed_and_restored(self):
        p = self.notizen()
        root = Path(p["path"])
        (root / ".claude").mkdir()
        old = json.dumps({"permissions": {"allow": ["Read"]}})
        (root / ".claude" / "settings.json").write_text(old, "utf-8")
        p = self.notizen()
        plan = self.preview(p)
        self.assertTrue(plan["existing"])
        self.assertRegex(plan["renamed_name"], r"^settings\.vorher-\d{4}-\d{2}-\d{2}-\d{4}\.json$")

        status, data = self.apply(p, plan)
        self.assertEqual(status, 200, data)
        renamed = Path(data["change"]["relocate"]["renamed_to"])
        self.assertEqual(renamed.read_text("utf-8"), old)
        self.assertIn("Stop", (root / ".claude" / "settings.json").read_text("utf-8"))
        # Die umbenannte Datei wird nun selbst als „nicht gelesen“ gemeldet und lässt sich öffnen
        project = next(x for x in data["scan"]["projects"] if x["relative"] == "Notizen")
        self.assertEqual([m["relative"] for m in project["misplaced"]], [f".claude/{renamed.name}"])
        status, _ = self.request("POST", "/api/open", {"path": str(renamed)})
        self.assertEqual(status, 200)

        status, _ = self.request("POST", "/api/undo", {"id": data["change"]["id"]})
        self.assertEqual(status, 200)
        self.assertEqual((root / ".claude" / "settings.json").read_text("utf-8"), old)
        self.assertTrue((root / "settings.json").is_file())
        self.assertFalse(renamed.exists())

    def test_changed_after_preview_is_refused(self):
        p = self.notizen()
        plan = self.preview(p)
        (Path(p["path"]) / "settings.json").write_text(json.dumps(HOOK), "utf-8")
        status, data = self.apply(p, plan)
        self.assertEqual(status, 409, data)
        self.assertTrue((Path(p["path"]) / "settings.json").is_file())

    def test_target_appearing_after_preview_is_refused(self):
        p = self.notizen()
        plan = self.preview(p)
        (Path(p["path"]) / ".claude").mkdir()
        (Path(p["path"]) / ".claude" / "settings.json").write_text("{}", "utf-8")
        status, _ = self.apply(p, plan)
        self.assertEqual(status, 409)
        self.assertEqual((Path(p["path"]) / ".claude" / "settings.json").read_text("utf-8"), "{}")

    def test_undo_refused_when_moved_file_was_edited(self):
        p = self.notizen()
        plan = self.preview(p)
        _, data = self.apply(p, plan)
        target = Path(p["path"]) / ".claude" / "settings.json"
        target.write_text("{}", "utf-8")
        status, _ = self.request("POST", "/api/undo", {"id": data["change"]["id"]})
        self.assertEqual(status, 409)
        self.assertEqual(target.read_text("utf-8"), "{}")

    def test_move_never_overwrites_existing_file(self):
        from scanner.relocate import move_no_overwrite
        root = Path(self.tmp.name)
        (root / "a.json").write_text("neu", "utf-8")
        (root / "b.json").write_text("alt", "utf-8")
        with self.assertRaises(OSError):
            move_no_overwrite(root / "a.json", root / "b.json")
        self.assertEqual((root / "b.json").read_text("utf-8"), "alt")
        self.assertEqual((root / "a.json").read_text("utf-8"), "neu")
        move_no_overwrite(root / "a.json", root / "c.json")
        self.assertFalse((root / "a.json").exists())
        self.assertEqual((root / "c.json").read_text("utf-8"), "neu")

    def test_unknown_file_is_refused(self):
        p = self.notizen()
        status, _ = self.request("POST", "/api/relocate/preview",
                                 {"project": p["path"], "relative": "../../etwas.json"})
        self.assertEqual(status, 409)


if __name__ == "__main__":
    unittest.main()
