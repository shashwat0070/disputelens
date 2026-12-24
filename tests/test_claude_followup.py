import unittest

from disputelens.claude_followup import audit, packets, prompt


class ClaudeFollowup(unittest.TestCase):
    def test_scoped_inputs_only(self):
        cases = packets()
        self.assertEqual(len(cases), 20)
        self.assertEqual(set(cases["4108"]), {"dp_demo_4108"})
        self.assertEqual(set(cases["4111"]), {"dp_demo_4111"})
        self.assertNotIn("use_4207_0", cases["4207"])
        self.assertIn("use_4207_1", cases["4207"])
        self.assertIn("note_4206", cases["4206"])
        self.assertNotIn("note_4207", cases["4207"])
        for field in ('"expected":', '"why":', '"revision":', '"route":'):
            self.assertNotIn(field, prompt())

    def test_wrong_case_and_missing_refs(self):
        row = {"id": "a", "claims": [{"text": "x", "refs": ["use_b"]},
                                     {"text": "y", "refs": []}]}
        self.assertEqual(audit([row], {"a": {"use_a": {}}})["a"],
                         [(1, "use_b"), (2, "missing or malformed citation")])

    def test_no_action_fields_no_repeated_cases(self):
        row = {"id": "a", "claims": [{"text": "x", "refs": ["use_a"]}]}
        for rows in ([], [row, row], [dict(row, decision="contest")],
                     [dict(row, claims=[])], [dict(row, id="b")]):
            with self.assertRaises(ValueError):
                audit(rows, {"a": {"use_a": {}}})

    def test_all_saved_claims_were_reviewed(self):
        import json
        from disputelens.claude_followup import OUT, digest, lines, review_counts
        snapshot = OUT / "drafts.jsonl"
        saved = json.loads((OUT / "review.json").read_text())
        self.assertEqual(digest(snapshot.read_bytes()), saved["drafts_sha256"])
        self.assertEqual(digest(prompt().encode()), saved["prompt_sha256"])
        rows = lines(snapshot)
        self.assertFalse(any(audit(rows, packets()).values()))
        self.assertEqual(sum(len(c["refs"]) for r in rows for c in r["claims"]), 97)
        self.assertEqual(review_counts(rows, saved),
                         {"ok": 35, "billing_wording": 14, "attribution": 1, "packet_gap": 7})
        for row in rows:
            for claim, grade in zip(row["claims"], saved["review"][row["id"]], strict=True):
                self.assertEqual("billed call" in claim["text"], grade == "billing_wording")
        saved["review"]["4101"].pop()
        with self.assertRaises(ValueError):
            review_counts(rows, saved)
