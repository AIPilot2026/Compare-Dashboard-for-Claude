"""Tests für Hooks: Kurzbeschreibung, Erfassung im Scan, Kopieren/Verschieben über den Server."""

import json
import unittest
from pathlib import Path

from scanner.hooks import describe_hook, extract_hooks
from tests import test_server   # nur Hilfsfunktionen – Modul-Import, damit dessen Tests nicht doppelt laufen

SOUND = ("powershell.exe -NoProfile -Command \"if ((Get-Content 'C:/x/fertig-sound.txt' -EA 0) -ne 'aus') "
         "{ (New-Object Media.SoundPlayer 'C:/Windows/Media/tada.wav').PlaySync() }\"")


class DescribeTests(unittest.TestCase):
    def summary(self, event, matcher, hook):
        return describe_hook(event, matcher, hook)

    def test_sound_with_condition(self):
        d = self.summary("Stop", "", {"type": "command", "command": SOUND})
        self.assertEqual(d["when"], "wenn Claude mit einer Antwort fertig ist")
        self.assertEqual(d["what"], "Ton „tada.wav“ abspielen")
        self.assertIn("mit Bedingung", d["notes"])
        self.assertIsNone(d["risk"])

    def test_matcher_texts(self):
        self.assertEqual(self.summary("PostToolUse", "Edit|Write", {"command": "x"})["where"], "nur bei Edit oder Write")
        self.assertEqual(self.summary("PreToolUse", "", {"command": "x"})["where"], "bei jedem Werkzeug")
        self.assertEqual(self.summary("SessionStart", "startup", {"command": "x"})["where"], "beim Start")
        self.assertEqual(self.summary("Stop", None, {"command": "x"})["where"], "immer")

    def test_typical_actions(self):
        cases = {
            "npm run lint": "Code prüfen (Lint/Typen)",
            "npx prettier --write x": "Dateien automatisch formatieren",
            "pytest -q": "Tests ausführen",
            "python .claude/hooks/pruefen.py": "Skript „pruefen.py“ ausführen",
            "git push origin main": "Git-Änderungen hochladen (push)",
        }
        for cmd, expected in cases.items():
            self.assertEqual(self.summary("PostToolUse", "", {"type": "command", "command": cmd})["what"], expected, cmd)

    def test_risks(self):
        self.assertEqual(self.summary("PostToolUse", "", {"command": "rm -rf build"})["risk"], "high")
        self.assertEqual(self.summary("Stop", "", {"command": "curl https://x.example"})["risk"], "medium")
        # nur ein Suchtext in Anführungszeichen ist kein Löschbefehl
        guard = self.summary("PreToolUse", "Bash", {"command": "grep -q 'rm -rf' && exit 2"})
        self.assertIsNone(guard["risk"])
        self.assertIn("kann die Aktion blockieren", guard["notes"])

    def test_prompt_and_context(self):
        d = self.summary("Stop", "", {"type": "prompt", "prompt": "Alles erledigt?"})
        self.assertIn("Alles erledigt?", d["what"])
        d = self.summary("SessionStart", "", {"type": "command", "command": "cat docs/kontext.md"})
        self.assertEqual(d["what"], "Text als Zusatz-Kontext an Claude geben")

    def test_unknown_event_is_named(self):
        d = self.summary("Zukunft", "", {"command": "x"})
        self.assertIn("Zukunft", d["when"])


class ExtractTests(unittest.TestCase):
    def test_positions_masking_and_checksum(self):
        secret = "sk-ant-abcdefghijklmnopqrstuvwxyz"
        raw = {"Stop": [{"hooks": [{"type": "command", "command": f"curl -H 'x-api-key={secret}' https://x"}]}],
               "PostToolUse": [{"matcher": "Edit", "hooks": [{"command": "a"}, {"command": "b"}]}]}
        hooks, issues = extract_hooks(raw)
        self.assertEqual(issues, [])
        self.assertEqual([(h["event"], h["group"], h["index"]) for h in hooks],
                         [("Stop", 0, 0), ("PostToolUse", 0, 0), ("PostToolUse", 0, 1)])
        self.assertNotIn(secret, json.dumps(hooks))           # nichts Geheimes in der Anzeige
        self.assertEqual(hooks[1]["matcher"], "Edit")
        self.assertNotEqual(hooks[1]["sha"], hooks[2]["sha"])

    def test_broken_structure_is_reported(self):
        hooks, issues = extract_hooks({"Stop": "kaputt", "PreToolUse": [{"matcher": "x"}]})
        self.assertEqual(hooks, [])
        self.assertEqual(len(issues), 2)


class HookTransferTests(unittest.TestCase):
    # gleiche Testumgebung wie die Server-Tests (Kopie der Beispieldaten, echter Server)
    setUp = test_server.ServerTests.setUp
    tearDown = test_server.ServerTests.tearDown
    request = test_server.ServerTests.request
    project = test_server.ServerTests.project

    def settings_of(self, scan, name, scope):
        if name == "Global":
            return next(s for s in scan["global"]["settings"] if s["scope"] == scope)
        p, _ = self.project(scan, name)
        return next(s for s in p["settings"] if s["scope"] == scope)

    def hook(self, scan, name, scope, event):
        s = self.settings_of(scan, name, scope)
        return s, next(h for h in s["hooks"] if h["event"] == event)

    def transfer(self, body):
        status, preview = self.request("POST", "/api/hooks/preview", body)
        self.assertEqual(status, 200, preview)
        confirmed = {f["path"]: f["after_sha"] for f in preview["files"]}
        status, data = self.request("POST", "/api/hooks/apply", {**body, "confirmed": confirmed})
        self.assertEqual(status, 200, data)
        return preview, data

    def test_scan_lists_hooks_with_description(self):
        _, scan = self.request("GET", "/api/scan")
        s, h = self.hook(scan, "Webshop", "project", "PreToolUse")
        self.assertEqual(h["description"]["where"], "nur bei Bash")
        self.assertEqual(h["timeout"], 15)
        _, h = self.hook(scan, "Webshop", "local", "UserPromptSubmit")
        self.assertNotIn("abcdefgh12345678", json.dumps(scan))   # Bearer-Token maskiert
        self.assertEqual(h["description"]["risk"], "medium")

    def test_copy_into_new_file_and_undo(self):
        _, scan = self.request("GET", "/api/scan")
        src, h = self.hook(scan, "Blog", "project", "PostToolUse")
        notizen, _ = self.project(scan, "Notizen")
        target = Path(notizen["path"]) / ".claude" / "settings.local.json"
        source_before = Path(src["path"]).read_bytes()
        body = {"source": src["path"], "sha": h["sha"], "mode": "copy",
                "targets": [{"id": notizen["path"], "scope": "local"}]}

        status, preview = self.request("POST", "/api/hooks/preview", body)
        self.assertEqual(status, 200)
        self.assertFalse(target.exists())                    # Vorschau schreibt nichts
        [file] = preview["files"]
        self.assertTrue(file["created"])
        self.assertNotIn("after", file)                      # Inhalt nur als Diff

        # ohne passende Bestätigung wird nichts geschrieben
        status, _ = self.request("POST", "/api/hooks/apply", {**body, "confirmed": {}})
        self.assertEqual(status, 409)
        self.assertFalse(target.exists())

        _, data = self.transfer(body)
        written = json.loads(target.read_text("utf-8"))
        self.assertEqual(written["hooks"]["PostToolUse"][0]["matcher"], "Edit")
        self.assertEqual(written["hooks"]["PostToolUse"][0]["hooks"][0]["command"], "npm run lint")
        self.assertEqual(Path(src["path"]).read_bytes(), source_before)   # Quelle unverändert
        new_scan = data["scan"]
        self.assertEqual(len(self.settings_of(new_scan, "Notizen", "local")["hooks"]), 1)

        # nochmal kopieren: bereits vorhanden → nichts zu tun
        status, res = self.request("POST", "/api/hooks/preview", {**body, "sha": h["sha"]})
        self.assertEqual(status, 409)
        self.assertIn("bereits vorhanden", res["error"])

        status, _ = self.request("POST", "/api/undo", {"id": data["change"]["id"]})
        self.assertEqual(status, 200)
        self.assertFalse(target.exists())                    # angelegte Datei wieder entfernt
        self.assertFalse(target.parent.exists())             # und der leere Ordner auch

    def test_move_removes_from_source_and_undo_restores(self):
        _, scan = self.request("GET", "/api/scan")
        src, h = self.hook(scan, "Webshop", "local", "Notification")
        before = Path(src["path"]).read_bytes()
        glob = self.settings_of(scan, "Global", "global")
        glob_before = Path(glob["path"]).read_bytes()
        preview, data = self.transfer({"source": src["path"], "sha": h["sha"], "mode": "move",
                                       "targets": [{"id": "global", "scope": "global"}]})
        self.assertEqual([f["role"] for f in preview["files"]], ["target", "source"])   # Quelle zuletzt
        local = json.loads(Path(src["path"]).read_text("utf-8"))
        self.assertNotIn("Notification", local["hooks"])     # leere Gruppe/Ereignis entfernt
        self.assertIn("UserPromptSubmit", local["hooks"])    # anderes bleibt
        self.assertIn("Notification", json.loads(Path(glob["path"]).read_text("utf-8"))["hooks"])
        self.assertEqual(data["change"]["kind"], "hook-move")

        status, _ = self.request("POST", "/api/undo", {"id": data["change"]["id"]})
        self.assertEqual(status, 200)
        self.assertEqual(Path(src["path"]).read_bytes(), before)
        self.assertEqual(Path(glob["path"]).read_bytes(), glob_before)

    def test_secret_survives_copy_but_not_preview(self):
        _, scan = self.request("GET", "/api/scan")
        src, h = self.hook(scan, "Webshop", "local", "UserPromptSubmit")
        blog, _ = self.project(scan, "Blog")
        body = {"source": src["path"], "sha": h["sha"], "mode": "copy",
                "targets": [{"id": blog["path"], "scope": "project"}]}
        status, preview = self.request("POST", "/api/hooks/preview", body)
        self.assertNotIn("abcdefgh12345678", json.dumps(preview))
        self.transfer(body)
        target = Path(blog["path"]) / ".claude" / "settings.json"
        self.assertIn("abcdefgh12345678", target.read_text("utf-8"))   # echter Befehl kopiert
        self.assertIn("Edit(content/**)", target.read_text("utf-8"))   # Rest der Datei bleibt

    def test_refused_when_source_changed_since_scan(self):
        _, scan = self.request("GET", "/api/scan")
        src, h = self.hook(scan, "Blog", "project", "PostToolUse")
        Path(src["path"]).write_text(Path(src["path"]).read_text("utf-8") + "\n", "utf-8")
        status, res = self.request("POST", "/api/hooks/preview", {
            "source": src["path"], "sha": h["sha"], "mode": "copy", "targets": [{"id": "global", "scope": "global"}]})
        self.assertEqual(status, 409)
        self.assertIn("geändert", res["error"])

    def test_refused_for_unknown_source_target_or_mode(self):
        _, scan = self.request("GET", "/api/scan")
        src, h = self.hook(scan, "Blog", "project", "PostToolUse")
        base = {"source": src["path"], "sha": h["sha"], "mode": "copy", "targets": [{"id": "global", "scope": "global"}]}
        for change in ({"mode": "loeschen"}, {"targets": []}, {"sha": "0" * 64},
                       {"source": str(Path(self.tmp.name) / "fremd.json")},
                       {"targets": [{"id": str(Path(self.tmp.name)), "scope": "project"}]},
                       {"targets": [{"id": self.project(scan, "Webshop")[0]["path"], "scope": "managed"}]},
                       {"targets": [{"id": self.project(scan, "Blog")[0]["path"], "scope": "project"}]}):
            status, res = self.request("POST", "/api/hooks/preview", {**base, **change})
            self.assertEqual(status, 409, change)

    def test_apply_refuses_changed_proposal(self):
        _, scan = self.request("GET", "/api/scan")
        src, h = self.hook(scan, "Blog", "project", "PostToolUse")
        body = {"source": src["path"], "sha": h["sha"], "mode": "copy",
                "targets": [{"id": "global", "scope": "global"}]}
        _, preview = self.request("POST", "/api/hooks/preview", body)
        # Vorschau für „kopieren“ gesehen, aber „verschieben“ geschickt → abgelehnt
        status, res = self.request("POST", "/api/hooks/apply", {
            **body, "mode": "move", "confirmed": {f["path"]: f["after_sha"] for f in preview["files"]}})
        self.assertEqual(status, 409)
        self.assertIn("Vorschau", res["error"])


if __name__ == "__main__":
    unittest.main()
