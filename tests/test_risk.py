"""Tests für die Risiko-Kennzeichnung weit gefasster Erlaubnisse."""

import json
import tempfile
import unittest
from pathlib import Path

from scanner.analysis import rule_risk
from scanner.scan import run_scan


def level(tool, spec=None):
    risk = rule_risk(tool, spec)
    return risk["level"] if risk else None


class RuleRiskTests(unittest.TestCase):
    def test_shell(self):
        self.assertEqual(level("Bash"), "high")
        self.assertEqual(level("Bash", "*"), "high")
        self.assertEqual(level("PowerShell"), "high")
        self.assertEqual(level("Bash", "rm *"), "medium")
        self.assertEqual(level("Bash", "git push *"), "medium")
        self.assertEqual(level("Bash", "curl *"), "medium")
        self.assertEqual(level("PowerShell", "Remove-Item *"), "medium")
        self.assertIsNone(level("Bash", "git status"))
        self.assertIsNone(level("Bash", "npm test *"))

    def test_edit(self):
        self.assertEqual(level("Edit"), "medium")
        self.assertEqual(level("Write", "**"), "medium")
        self.assertEqual(level("Edit", "~/.ssh/**"), "high")
        self.assertEqual(level("Edit", "//etc/**"), "high")
        self.assertEqual(level("Edit", "C:/Windows/**"), "high")
        self.assertIsNone(level("Edit", "src/**"))
        self.assertIsNone(level("Edit", "/docs/**"))          # relativ zum Projekt

    def test_other_tools(self):
        self.assertEqual(level("WebFetch"), "medium")
        self.assertIsNone(level("WebFetch", "domain:example.com"))
        self.assertIsNone(level("Read"))
        self.assertIsNone(level("Grep"))


class RiskFindingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.glob = base / "home" / ".claude"
        self.root = base / "Projekte"

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, path: Path, data: dict):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), "utf-8")

    def scan(self):
        return run_scan(self.glob, [self.root], managed_paths=[])

    def risks(self, scan, name):
        if name == "global":
            findings = scan["analysis"]["global"]["findings"]
        else:
            p = next(p for p in scan["projects"] if p["name"] == name)
            findings = scan["analysis"]["projects"][p["path"]]["findings"]
        return {f["rule_key"]: f for f in findings if f["type"] == "risk"}

    def test_project_risks_and_levels(self):
        self.write(self.glob / "settings.json", {"permissions": {"allow": ["Read"]}})
        self.write(self.root / "Weit" / ".claude" / "settings.json", {
            "permissions": {"allow": ["Bash", "Edit", "Bash(git status)", "Edit(src/**)"],
                            "defaultMode": "bypassPermissions"},
            "enableAllProjectMcpServers": True})
        scan = self.scan()
        risks = self.risks(scan, "Weit")
        self.assertEqual({k: f["level"] for k, f in risks.items()}, {
            "Bash": "warning", "Edit": "info",
            "permissions.defaultMode": "warning", "enableAllProjectMcpServers": "info"})
        self.assertEqual(risks["Bash"]["title"], "Hohes Risiko")
        self.assertIsNone(risks["Bash"]["fix"])               # bewusste Entscheidung, keine Auto-Korrektur
        rows = {r["key"]: r for r in scan["analysis"]["projects"][scan["projects"][0]["path"]]["rows"]}
        self.assertEqual(rows["Bash"]["risk"], "high")
        self.assertIsNone(rows["Bash(git status)"]["risk"])
        rule = scan["projects"][0]["settings"][0]["permissions"]["allow"][0]
        self.assertEqual(rule["risk"]["level"], "high")       # für die Anzeige an der Regel

    def test_global_risk_is_reported_under_global_only(self):
        self.write(self.glob / "settings.json", {"permissions": {"allow": ["Bash"]}})
        (self.root / "Erbt").mkdir(parents=True)
        scan = self.scan()
        self.assertEqual(list(self.risks(scan, "global")), ["Bash"])
        self.assertEqual(self.risks(scan, "Erbt"), {})

    def test_no_risk_finding_when_rule_is_overridden(self):
        self.write(self.glob / "settings.json", {"permissions": {"deny": ["Bash"]}})
        self.write(self.root / "Gesperrt" / ".claude" / "settings.json", {"permissions": {"allow": ["Bash"]}})
        scan = self.scan()
        self.assertEqual(self.risks(scan, "Gesperrt"), {})     # global deny gewinnt – kein Risiko


if __name__ == "__main__":
    unittest.main()
