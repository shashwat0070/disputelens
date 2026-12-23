import json
import unittest
from disputelens.engine import case_events, investigate
from disputelens.second_opinion import model_input, validate_output


class ModelBoundary(unittest.TestCase):
    def setUp(self):
        self.report = investigate(case_events()["1042"])

    def test_no_sibling_or_answer_in_model_context(self):
        payload = json.dumps(model_input(self.report))
        for text in ("Production", "18,000", "sub_1042b", '"decision"'):
            self.assertNotIn(text, payload)

    def test_output_with_foreign_or_missing_citation_rejected(self):
        for refs in [["use_1042b"], [], None]:
            with self.assertRaises(ValueError):
                validate_output({"decision":"contest", "citations":refs}, self.report)

    def test_only_read_only_fields_survive(self):
        valid = validate_output({"decision":"accept","citations":["sub_1042"],"submit":True}, self.report)
        self.assertEqual(valid, {"decision":"accept","citations":["sub_1042"]})
