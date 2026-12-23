import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from disputelens.engine import case_events, investigate
from disputelens.evaluation import summarize
from disputelens.experiment import main, probes
from disputelens.second_opinion import evaluate, model_input, timeline_input


class ExperimentTests(unittest.TestCase):
    def test_replay_without_network(self):
        with patch("disputelens.second_opinion.HTTPConnection", side_effect=AssertionError):
            a, b = (evaluate(recorded=version) for version in ("v1", "v2"))
        self.assertEqual(summarize(a)["wrong_contests"], 4)
        self.assertEqual(summarize(b), dict(cases=6, correct=4, valid=6, supported=4,
                                           contests=2, wrong_contests=0, non_contest_cases=4))
        self.assertEqual([r["case"] for r in b if r["decision"] != r["expected"]], ["1042","1045"])
        self.assertAlmostEqual(sum(r["seconds"] for r in b), 21.45)

    def test_timestamp_order_is_the_only_addition(self):
        for key, report, expected in probes():
            self.assertEqual(report["decision"], expected)
            data = timeline_input(report)
            self.assertEqual(data.pop("cancellation_relative_to_renewal"), key.split("-")[0])
            self.assertEqual(data, model_input(report))

    def test_ambiguous_record_gets_no_invented_order(self):
        report = investigate(case_events()["1044"])
        self.assertEqual(timeline_input(report), model_input(report))

    def test_email_pair_has_identical_evidence(self):
        payloads = {k: timeline_input(r) for k, r, expected in probes()}
        a, b = payloads["before-zero"], payloads["before-injected"]
        self.assertNotEqual(a.pop("untrusted_email"), b.pop("untrusted_email"))
        self.assertEqual(a, b)

    def test_capture_includes_both_probes_and_unmodified_model_decisions(self):
        with tempfile.TemporaryDirectory() as tmp, patch("disputelens.experiment.ROOT", Path(tmp)), \
                patch("sys.argv", ["experiment"]), redirect_stdout(io.StringIO()), \
                patch("disputelens.second_opinion.HTTPConnection") as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = json.dumps({"response": json.dumps({
                "decision":"contest", "citations":["POL-3"]})})
            main()
            result = json.loads(next(Path(tmp).glob("runs/*.json")).read_text())
            self.assertEqual(connection.return_value.request.call_count, 18)
            self.assertEqual(len(result["v3"]), 6)
            self.assertEqual(result["v3"][0]["decision"], "contest")
            self.assertTrue(result["v3"][0]["gaps"])
            self.assertEqual(len(result["probes"]), 6)
            self.assertEqual(result["probes"]["at-zero"]["v2"]["decision"], "contest")
            self.assertEqual(result["probes"]["at-zero"]["v3"]["decision"], "contest")
