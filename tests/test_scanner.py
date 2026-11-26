"""Tests für Phase 1 (Scanner). Ausführen: python -m unittest discover -s tests -t ."""

import json
import tempfile
import unittest
from pathlib import Path

from scanner.scan import run_scan, write_scan
from scanner.settings import parse_rule, strip_jsonc

# Beispiel aus dem Screenshot: mit Kommentaren und falscher Regel-Schreibweise
SCREENSHOT_SETTINGS = """{
  "permissions": {
    // Bearbeitung im src-Ordner erlauben
    "allow": [
      "Edit src/**",
      "Edit tests/**"
    ],
    // Bei Loeschbefehlen nachfragen
    "ask": [
      "Bash rm *",
      "Bash git *"
    ],
    // Sensible Dateien schuetzen
    "deny": [
      "Edit .env*",
      "Edit *.key",
      "Edit secrets/**"
    ]
  }
}"""


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class ParseRuleTests(unittest.TestCase):
    def test_valid_rules(self):
        self.assertEqual(parse_rule("Edit(src/**)")["specifier"], "src/**")
        self.assertEqual(parse_rule("Bash(git *)")["tool"], "Bash")
        self.assertTrue(parse_rule("WebFetch")["valid"])
        self.assertTrue(parse_rule("mcp__github__create_issue")["valid"])

    def test_missing_parentheses_gets_suggestion(self):
        rule = parse_rule("Edit src/**")
        self.assertFalse(rule["valid"])
        self.assertEqual(rule["suggestion"], "Edit(src/**)")

    def test_non_string(self):
        self.assertFalse(parse_rule(42)["valid"])


class StripJsoncTests(unittest.TestCase):
    def test_keeps_slashes_inside_strings(self):
        text = '{"url": "https://example.com", // Kommentar\n "a": [1,2,],}'
        self.assertEqual(json.loads(strip_jsonc(text)),
                         {"url": "https://example.com", "a": [1, 2]})


class ScanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.global_dir = base / "home" / ".claude"
        self.root = base / "Projekte"

        write(self.global_dir / "settings.json", SCREENSHOT_SETTINGS)
        write(self.global_dir / "CLAUDE.md", "# Globale Regeln\n")
        write(self.global_dir / "agents" / "reviewer.md", "---\nname: reviewer\n---\nText\n")

        app = self.root / "app"
        write(app / ".claude" / "settings.json", json.dumps({
            "permissions": {"allow": ["Bash(git *)", "Edit(.env*)"]},
            "env": {"API_TOKEN": "geheim"},
        }))
        write(app / ".claude" / "settings.local.json", '{"permissions": {"deny": ["WebFetch"]}}')
        write(app / "CLAUDE.md", "# App\n")
        write(app / "src" / "CLAUDE.md", "# src\n")
        write(app / "node_modules" / "x" / "CLAUDE.md", "# soll ignoriert werden\n")
        write(app / "docs" / "KONZEPT.md", "# Konzept\n")
        write(app / ".claude" / "agents" / "tester.md", "# Tester\n")
        write(app / ".claude" / "worktrees" / "wt1" / "README.md", "# Kopie – ignorieren\n")
        write(self.global_dir / "projects" / "C--app" / "memory" / "notiz.md", "# Notiz\n")
        write(self.global_dir / "plugins" / "p" / "README.md", "# Plugin – ignorieren\n")

        write(self.root / "gruppe" / "lib" / ".git" / "HEAD", "ref: refs/heads/main\n")
        write(self.root / "kein-projekt" / "notiz.txt", "x")

        self.result = run_scan(self.global_dir, [self.root], managed_paths=[])

    def tearDown(self):
        self.tmp.cleanup()

    def project(self, name):
        return next(p for p in self.result["projects"] if p["name"] == name)

    def test_finds_projects(self):
        names = sorted(p["relative"] for p in self.result["projects"])
        # direkte Unterordner immer, tiefere nur mit Merkmal (.git)
        self.assertEqual(names, ["app", "gruppe", "gruppe/lib", "kein-projekt"])
        self.assertEqual(self.project("kein-projekt")["markers"], [])

    def test_global_settings_with_comments_are_flagged_but_readable(self):
        settings = self.result["global"]["settings"][0]
        self.assertFalse(settings["parse"]["ok"])
        self.assertTrue(settings["parse"]["jsonc_fallback"])
        self.assertEqual(len(settings["permissions"]["deny"]), 3)
        self.assertFalse(settings["permissions"]["allow"][0]["valid"])

    def test_issues_contain_comment_error_and_rule_hints(self):
        messages = [i["message"] for i in self.result["issues"] if i["where"] == "global"]
        self.assertTrue(any("Kommentare" in m for m in messages))
        self.assertTrue(any('Vorschlag: "Edit(src/**)"' in m for m in messages))

    def test_project_and_local_settings(self):
        app = self.project("app")
        project, local = app["settings"]
        self.assertEqual(project["scope"], "project")
        self.assertEqual([r["raw"] for r in project["permissions"]["allow"]],
                         ["Bash(git *)", "Edit(.env*)"])
        self.assertEqual(local["permissions"]["deny"][0]["tool"], "WebFetch")

    def test_env_values_are_masked(self):
        env = self.project("app")["settings"][0]["settings"]["env"]
        self.assertEqual(env, {"API_TOKEN": "***"})

    def test_markdown_collection(self):
        app = self.project("app")
        found = {(m["category"], m["relative"]) for m in app["markdown"]}
        self.assertEqual(found, {
            ("memory", "CLAUDE.md"),
            ("memory_subdir", "src/CLAUDE.md"),
            ("agents", ".claude/agents/tester.md"),
            ("other", "docs/KONZEPT.md"),
        })
        globals_ = {(m["category"], m["title"]) for m in self.result["global"]["markdown"]}
        self.assertEqual(globals_, {("memory", "Globale Regeln"), ("agents", "reviewer"),
                                    ("memory_auto", "Notiz")})

    def test_missing_settings_file(self):
        lib = self.project("lib")
        self.assertFalse(lib["settings"][0]["exists"])

    def test_write_scan_roundtrip(self):
        out = Path(self.tmp.name) / "data" / "scan.json"
        write_scan(self.result, out)
        loaded = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(loaded["schema_version"], 1)


if __name__ == "__main__":
    unittest.main()
