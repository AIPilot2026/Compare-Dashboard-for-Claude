"""Tests für Phase 4 und 6 auf Modulebene (AckStore, Korrektur-Bausteine)."""

import json
import tempfile
import unittest
from pathlib import Path

from scanner.acks import AckStore
from scanner.fixes import FixError, apply_ops, dump_settings, line_diff, parse_settings_text


class AckStoreTests(unittest.TestCase):
    def test_persist_and_reload(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bestaetigungen.json"
            store = AckStore(path)
            store.set(["a", "b"], True, {"a": {"title": "X"}})
            store.set(["b"], False)
            again = AckStore(path)
            self.assertEqual(list(again.all()), ["a"])
            self.assertEqual(again.all()["a"]["title"], "X")

    def test_rejected_and_switch_to_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = AckStore(Path(tmp) / "b.json")
            store.set(["a"], "rejected")
            self.assertEqual(AckStore(Path(tmp) / "b.json").all()["a"]["decision"], "rejected")
            store.set(["a"], "accepted")
            self.assertEqual(store.all()["a"]["decision"], "accepted")
            store.set(["a"], None)
            self.assertEqual(store.all(), {})
            with self.assertRaises(ValueError):
                store.set(["a"], "vielleicht")

    def test_old_entries_count_as_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "b.json"
            path.write_text(json.dumps({"version": 1, "acknowledged": {
                "a": {"acknowledged_at": "2026-11-05T10:00:00+00:00"}}}), "utf-8")
            entry = AckStore(path).all()["a"]
            self.assertEqual(entry["decision"], "accepted")
            self.assertEqual(entry["decided_at"], "2026-11-05T10:00:00+00:00")

    def test_broken_file_is_set_aside(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bestaetigungen.json"
            path.write_text("{kaputt", "utf-8")
            store = AckStore(path)
            self.assertEqual(store.all(), {})
            self.assertTrue((Path(tmp) / "bestaetigungen.defekt.json").exists())


class FixOpsTests(unittest.TestCase):
    def test_remove_and_replace(self):
        data = {"permissions": {"allow": ["A", "B"], "deny": ["C"]}}
        apply_ops(data, [{"action": "remove", "list": "deny", "raw": "C"},
                         {"action": "replace", "list": "allow", "raw": "B", "new": "B2"}])
        self.assertEqual(data, {"permissions": {"allow": ["A", "B2"]}})

    def test_missing_rule_raises(self):
        with self.assertRaises(FixError):
            apply_ops({"permissions": {"allow": []}}, [{"action": "remove", "list": "allow", "raw": "X"}])

    def test_jsonc_is_parsed_and_dumped_clean(self):
        data = parse_settings_text('{ // Kommentar\n "a": [1,], }')
        self.assertEqual(json.loads(dump_settings(data)), {"a": [1]})

    def test_line_diff(self):
        lines = line_diff("a\nb\nc\n", "a\nc\nd\n")
        self.assertEqual([(l["type"], l["text"]) for l in lines],
                         [(" ", "a"), ("-", "b"), (" ", "c"), ("+", "d")])


if __name__ == "__main__":
    unittest.main()
