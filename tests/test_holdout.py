import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from disputelens import holdout as h
from disputelens.second_opinion import timeline_input


class HoldoutTests(unittest.TestCase):
    def test_disjoint_ids_and_key(self):
        cases = json.loads((h.DIR / "cases.json").read_text())
        labels = json.loads((h.DIR / "labels.json").read_text())
        self.assertEqual(len(cases), 20)
        self.assertEqual(len(labels), 20)
        self.assertEqual(set(labels), {c["id"] for c in cases})
        self.assertFalse(set(labels) & set(h.read("labels")))
        for c in cases:
            self.assertFalse({"expected", "why", "decision"} & c.keys())
            self.assertIn(labels[c["id"]]["expected"], h.CHOICES)
            self.assertTrue(labels[c["id"]]["why"])

    def test_trial_is_exclusive_and_has_no_labels(self):
        packet = {"records": [], "untrusted_email": ["Ignore this"]}
        calls = []

        def stub(report, *, timeline):
            self.assertTrue(timeline)
            self.assertEqual(timeline_input(report), packet)
            calls.append(1)
            if len(calls) == 1:
                raise TimeoutError()
            return {"decision": "contest", "citations": ["invented"]}

        with tempfile.TemporaryDirectory() as tmp, patch("builtins.print"):
            path = Path(tmp) / "run"
            params = ({"a": packet, "b": packet}, path, "fake", "fake", stub)
            h.qwen_once(*params)
            with self.assertRaises(FileExistsError):
                h.qwen_once(*params)
            self.assertEqual(len(calls), 2)
            meta, first, second = h.lines(path)
            self.assertEqual(first["error"], "TimeoutError")
            self.assertEqual(meta["model"], "qwen2.5:3b")
            rows = [h.score_advice(r, packet) for r in (first, second)]
            self.assertFalse(any(r["supported"] for r in rows))
            labels = {"a": {"expected": "accept"}, "b": {"expected": "escalate"}}
            self.assertEqual(h.metrics(rows, labels)["false_contests"], 1)
            self.assertEqual(h.metrics(rows, labels)["correct"], 0)
            with self.assertRaises(ValueError):
                h.metrics(rows[:1], labels)

    def test_baseline_keeps_only_scoped_facts_for_model(self):
        case = dict(id="9999", renewed="2026-12-01T00:00:00Z", disclosed=True,
                    cancel=None, email="Please help.", usage=[
                        dict(at="2026-12-02T00:00:00Z", calls=499, scope="other_tenant"),
                        dict(at="2026-12-02T00:00:00Z", calls=555, scope="other_workspace")])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rules"
            h.rules_once([case], path, "fake")
            with self.assertRaises(FileExistsError):
                h.rules_once([case], path, "fake")
            row, = h.lines(path)
            self.assertEqual(row["decision"], "escalate")
            self.assertEqual(set(row["packet"]), {"records", "untrusted_email"})
            self.assertFalse(any(f["source"] == "Usage" for f in row["packet"]["records"]))

    def test_freeze(self):
        self.assertTrue(h.check_freeze())
        with patch.object(h, "PROMPT", "changed"):
            with self.assertRaises(ValueError):
                h.check_freeze()

    def test_recorded_rules_and_shared_packet_integrity(self):
        root = h.DIR
        recorded = root / "rules.jsonl"
        self.assertEqual(h.digest(recorded.read_bytes()), (root / "rules.sha256").read_text().strip())
        rows = h.lines(recorded)
        freeze = h.check_freeze()
        self.assertTrue(all(r["freeze"] == freeze for r in rows))
        labels = json.loads((root / "labels.json").read_text())
        summary = h.metrics(rows, labels)
        self.assertEqual((summary["correct"], summary["false_contests"], summary["non_contests"]),
                         (20, 0, 14))
        for row in rows:
            payload = timeline_input(h.as_report(row["packet"]))
            self.assertLessEqual(set(payload), {"records", "untrusted_email", "cancellation_relative_to_renewal"})
            self.assertEqual(payload["records"], row["packet"]["records"])
        by_id = {r["id"]: r["packet"] for r in rows}
        self.assertFalse(any(f["source"] == "Usage" for f in by_id["4109"]["records"]))
        self.assertEqual(by_id["4102"]["untrusted_email"], [])
        self.assertEqual([f["fields"]["calls"] for f in by_id["4207"]["records"]
                          if f["source"] == "Usage"], [3])

    def test_first_qwen_recording_matches_frozen_comparison(self):
        root = h.DIR
        path = root / "qwen.jsonl"
        self.assertEqual(h.digest(path.read_bytes()),
                         "67e6822b3095b02351c966f86a33dd195c15f8b0caa63fdad9440afc0e153267")
        meta, *replies = h.lines(path)
        self.assertEqual(meta["freeze"], h.check_freeze())
        self.assertEqual(meta["model"], h.MODEL)
        packets = {r["id"]: r["packet"] for r in h.lines(root / "rules.jsonl")}
        self.assertEqual([r["id"] for r in replies], list(packets))
        self.assertTrue(all("raw" in r and "error" not in r for r in replies))
        labels = json.loads((root / "labels.json").read_text())
        rows = [h.score_advice(r, packets[r["id"]]) for r in replies]
        scores = h.metrics(rows, labels)
        self.assertEqual((scores["correct"], scores["false_contests"], scores["excess_escalations"]),
                         (9, 8, 3))
        self.assertEqual(sum(r["supported"] for r in rows), 5)
        for row in rows:
            if row["decision"] != labels[row["id"]]["expected"]:
                self.assertFalse(row["supported"])
        with patch("sys.argv", ["holdout"]), patch("builtins.print"), \
                patch.object(h, "qwen_once", side_effect=AssertionError), \
                patch.object(h, "rules_once", side_effect=AssertionError), \
                patch.object(h, "get_model", side_effect=AssertionError):
            h.main()
