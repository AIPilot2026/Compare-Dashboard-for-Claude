"""Tests für den Datenschutz: Geheimnisse in Texten und plattformneutrale Voreinstellungen."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import scanner.config as config
import scanner.userconfig as uc
from scanner.mcp import describe
from scanner.scan import run_scan
from scanner.settings import mask_secrets, mask_text

TOKEN = "ghp_" + "A" * 36


class MaskTextTests(unittest.TestCase):
    def test_masks_secrets_inside_text(self):
        cases = {
            f"curl -H 'Authorization: Bearer {TOKEN}' https://x": "Bearer ***",
            "tool --token=abc123SECRET": "--token=***",
            "tool --api-key geheim42": "--api-key ***",
            "https://mcp.example.com/sse?api_key=SECRET123&x=1": "api_key=***&x=1",
            "https://nutzer:passwort@host/pfad": "https://***@host/pfad",
            "export KEY=sk-ant-api03-abcdefghijklmnopqrstuv": "***",
            "AKIAABCDEFGHIJKLMNOP": "***",
        }
        for raw, expected in cases.items():
            masked = mask_text(raw)
            self.assertIn(expected, masked, raw)
            self.assertNotIn("SECRET", masked)
            self.assertNotIn("geheim42", masked)
            self.assertNotIn("passwort", masked)

    def test_normal_text_unchanged(self):
        for text in ["npm run lint", "git push origin main", "Edit(src/**)", "opus",
                     "https://api.githubcopilot.com/mcp/", "PostToolUse", "Bash(rm *)"]:
            self.assertEqual(mask_text(text), text)

    def test_mask_secrets_reaches_nested_hook_commands(self):
        data = {"hooks": {"PostToolUse": [{"matcher": "Edit", "hooks": [
            {"type": "command", "command": f"notify --token {TOKEN}"}]}]}}
        self.assertNotIn(TOKEN, json.dumps(mask_secrets(data)))

    def test_mcp_target_is_masked(self):
        t = describe("x", {"url": "https://h/sse?token=abc123&q=1"}, "project", Path("."))["target"]
        self.assertEqual(t, "https://h/sse?token=***&q=1")
        t = describe("y", {"command": "server", "args": ["--token", "abc123"]}, "project", Path("."))["target"]
        self.assertNotIn("abc123", t)

    def test_scan_result_contains_no_secret(self):
        with tempfile.TemporaryDirectory() as tmp:
            g = Path(tmp) / "home" / ".claude"
            g.mkdir(parents=True)
            (g / "settings.json").write_text(json.dumps({
                "hooks": {"Stop": [{"hooks": [{"type": "command", "command": f"curl -H 'Authorization: Bearer {TOKEN}' x"}]}]},
                "statusLine": {"type": "command", "command": "bar --password=Geheim123"},
                "env": {"API_TOKEN": "auch-geheim"}}), "utf-8")
            (Path(tmp) / "home" / ".claude.json").write_text(json.dumps({
                "mcpServers": {"m": {"url": "https://m.example/sse?api_key=MCPGEHEIM"}}}), "utf-8")
            (Path(tmp) / "P" / "A").mkdir(parents=True)
            text = json.dumps(run_scan(g, [Path(tmp) / "P"], managed_paths=[]), ensure_ascii=False)
            for secret in (TOKEN, "Geheim123", "auch-geheim", "MCPGEHEIM"):
                self.assertNotIn(secret, text)


class PlatformDefaultsTests(unittest.TestCase):
    def test_managed_settings_per_platform(self):
        for platform, expected in [("win32", "ClaudeCode"), ("darwin", "/Library/Application Support/ClaudeCode"),
                                   ("linux", "/etc/claude-code")]:
            with mock.patch.object(sys, "platform", platform):
                paths = [p.as_posix() for p in config._managed_settings()]
            self.assertTrue(any(expected in p for p in paths), (platform, paths))
            self.assertTrue(all(p.endswith("managed-settings.json") for p in paths))

    def test_data_dir_per_platform(self):
        env = {k: v for k, v in __import__("os").environ.items()
               if k not in ("DASHBOARD_DATA_DIR", "LOCALAPPDATA", "XDG_DATA_HOME")}
        with mock.patch.dict("os.environ", env, clear=True):
            with mock.patch.object(sys, "platform", "darwin"):
                self.assertIn("Application Support", str(config._default_data_dir()))
            with mock.patch.object(sys, "platform", "linux"):
                self.assertTrue(str(config._default_data_dir()).replace("\\", "/").endswith(
                    ".local/share/dashboard-fuer-claude"))
        with mock.patch.dict("os.environ", {"DASHBOARD_DATA_DIR": "/tmp/x"}):
            self.assertEqual(config._default_data_dir(), Path("/tmp/x"))

    def test_project_folder_suggestions_only_existing(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "Projects").mkdir()
            (home / "code").mkdir()
            roots = [home / n for n in ("Projekte", "Projects", "code", "dev")]
            with mock.patch.object(uc, "PROJECT_ROOTS", roots):
                suggested = uc.default_config()["project_roots"]
            self.assertEqual([Path(p).name for p in suggested], ["Projects", "code"])


if __name__ == "__main__":
    unittest.main()
