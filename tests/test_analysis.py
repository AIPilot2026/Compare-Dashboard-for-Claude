"""Tests für Phase 2 (Konflikt-Analyse)."""

import json
import tempfile
import unittest
from pathlib import Path

from scanner.analysis import glob_to_regex, spec_covers
from scanner.scan import run_scan

# Globale Rechte wie im Screenshot, aber in korrekter Schreibweise
GLOBAL = {
    "permissions": {
        "allow": ["Edit(src/**)", "Edit(tests/**)"],
        "ask": ["Bash(rm *)", "Bash(git *)"],
        "deny": ["Edit(.env*)", "Edit(*.key)", "Edit(secrets/**)"],
        "defaultMode": "default",
    }
}

PROJECT = {
    "permissions": {
        "allow": [
            "Bash(git *)",               # Widerspruch: global ask
            "Edit(.env*)",               # Widerspruch: global deny
            "Edit(secrets/config.json)", # wirkungslos: deny secrets/**
            "Edit(config/app.key)",      # wirkungslos: deny *.key (jeder Ordner)
            "Edit(docs/**)",             # Erweiterung
        ],
        "defaultMode": "acceptEdits",    # abweichende Einstellung (wichtig)
    }
}

LOCAL = {
    "permissions": {
        "allow": ["Edit(**)"],           # Überlappung mit allen deny-Regeln
        "deny": ["WebFetch"],            # Einschränkung
    },
    "model": "opus",                     # abweichende Einstellung
}


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


class PatternTests(unittest.TestCase):
    def test_glob(self):
        self.assertTrue(glob_to_regex("src/**").fullmatch("src/a/b.py"))
        self.assertTrue(glob_to_regex("**/*.key").fullmatch("a.key"))
        self.assertFalse(glob_to_regex("src/*").fullmatch("src/a/b.py"))

    def test_covers(self):
        self.assertTrue(spec_covers("edit", "secrets/**", "secrets/config.json"))
        self.assertTrue(spec_covers("edit", "*.key", "config/app.key"))
        self.assertTrue(spec_covers("edit", "**", ".env*"))
        self.assertFalse(spec_covers("edit", "src/**", "docs/a.md"))
        self.assertTrue(spec_covers("bash", "git *", "git push origin"))
        self.assertFalse(spec_covers("bash", "rm *", "git status"))
        self.assertTrue(spec_covers("bash", None, "git status"))


class AnalysisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        base = Path(cls.tmp.name)
        glob_dir = base / "home" / ".claude"
        root = base / "Projekte"
        write_json(glob_dir / "settings.json", GLOBAL)
        write_json(root / "app" / ".claude" / "settings.json", PROJECT)
        write_json(root / "app" / ".claude" / "settings.local.json", LOCAL)
        (root / "leer").mkdir(parents=True)
        cls.scan = run_scan(glob_dir, [root], managed_paths=[])
        projects = {p["name"]: p["path"] for p in cls.scan["projects"]}
        cls.app = cls.scan["analysis"]["projects"][projects["app"]]
        cls.leer = cls.scan["analysis"]["projects"][projects["leer"]]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def findings(self, type_, key=None):
        return [f for f in self.app["findings"]
                if f["type"] == type_ and (key is None or f["rule_key"] == key)]

    def row(self, key):
        return next(r for r in self.app["rows"] if r["key"] == key)

    def test_contradiction_allow_deny_is_error(self):
        [f] = self.findings("contradiction", "Edit(.env*)")
        self.assertEqual(f["level"], "error")
        self.assertEqual(self.row("Edit(.env*)")["effective"], "deny")

    def test_contradiction_allow_ask_is_warning(self):
        [f] = self.findings("contradiction", "Bash(git *)")
        self.assertEqual(f["level"], "warning")
        self.assertEqual(self.row("Bash(git *)")["effective"], "ask")

    def test_shadowed_rules(self):
        for key in ("Edit(secrets/config.json)", "Edit(config/app.key)"):
            [f] = self.findings("shadowed", key)
            self.assertEqual(f["level"], "warning")
            self.assertEqual(self.row(key)["effective"], "deny")
        self.assertEqual(self.row("Edit(config/app.key)")["restricted_by"][0]["key"], "Edit(*.key)")

    def test_overlap_for_broad_allow(self):
        [f] = self.findings("overlap", "Edit(**)")
        restrictors = {i["raw"] for i in f["involved"] if i["list"] == "deny"}
        self.assertEqual(restrictors, {"Edit(.env*)", "Edit(*.key)", "Edit(secrets/**)"})

    def test_differences(self):
        kinds = {f["rule_key"]: f["title"] for f in self.findings("difference")}
        self.assertEqual(kinds["Edit(docs/**)"], "Erweiterung")
        self.assertEqual(kinds["WebFetch"], "Einschränkung")
        self.assertNotIn("Edit(secrets/config.json)", kinds)   # schon als wirkungslos gemeldet

    def test_inherited_rules_have_no_finding(self):
        self.assertEqual(self.findings("difference", "Edit(src/**)"), [])
        self.assertEqual(self.row("Edit(src/**)")["cells"], {"global": ["allow"]})

    def test_setting_differences(self):
        levels = {f["rule_key"]: f["level"] for f in self.findings("setting")}
        self.assertEqual(levels, {"permissions.defaultMode": "warning", "model": "info"})

    def test_status_and_fingerprints(self):
        self.assertEqual(self.app["status"], "conflict")
        self.assertEqual(self.leer["status"], "clean")
        ids = [f["fingerprint"] for f in self.app["findings"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_global_rules_appear_in_empty_project_table(self):
        self.assertEqual(len(self.leer["rows"]), 7)
        self.assertEqual(self.leer["findings"], [])

    def test_fingerprint_stable_between_scans(self):
        again = run_scan(Path(self.tmp.name) / "home" / ".claude",
                         [Path(self.tmp.name) / "Projekte"], managed_paths=[])
        app_path = next(p["path"] for p in again["projects"] if p["name"] == "app")
        new = {f["fingerprint"] for f in again["analysis"]["projects"][app_path]["findings"]}
        self.assertEqual(new, {f["fingerprint"] for f in self.app["findings"]})


if __name__ == "__main__":
    unittest.main()
