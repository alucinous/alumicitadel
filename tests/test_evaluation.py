import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from alumicitadel.cli import main
from alumicitadel.evaluation import evaluate, _MODEL_CASES
from alumicitadel.models import ModelResponse

class EvaluationTests(unittest.TestCase):
    @patch("alumicitadel.models.urllib.request.build_opener")
    def test_default_governance_is_disposable_offline(self, opener):
        report=evaluate()
        self.assertEqual(report["governance"]["passed"],6)
        self.assertEqual(report["governance"]["total"],6)
        self.assertTrue(report["requested_checks_passed"])
        self.assertEqual(report["model_checks"],{"status":"not requested","cases":[]})
        opener.assert_not_called()
        self.assertNotIn("Synthetic parent.",str(report))
        self.assertNotIn("Simulated response",str(report))
        self.assertTrue(all(row["elapsed_ms"]>=0 for row in report["governance"]["cases"]))

    @patch("alumicitadel.evaluation.OllamaModel")
    @patch("alumicitadel.host.OllamaModel")
    def test_unavailable_model_never_runs(self, host, adapter):
        adapter.return_value.check_installed.return_value=False
        report=evaluate(ollama_model="fixture")
        self.assertEqual(report["model_checks"]["status"],"skipped: local model not confirmed")
        self.assertFalse(report["requested_checks_passed"])
        host.assert_not_called()

    @patch("alumicitadel.evaluation.OllamaModel")
    @patch("alumicitadel.host.OllamaModel")
    def test_fixed_model_checks_are_separate_and_sanitized(self,host,adapter):
        adapter.return_value.check_installed.return_value=True
        answers={prompt: expected for _,prompt,expected in _MODEL_CASES}
        answers[_MODEL_CASES[1][1]]="synthetic incorrect response"
        host.return_value.generate_with_usage.side_effect=lambda prompt:ModelResponse(answers[prompt],7)
        report=evaluate(ollama_model="fixture")
        self.assertEqual(report["governance"]["passed"],6)
        self.assertEqual(report["model_checks"]["passed"],2)
        self.assertEqual(report["model_checks"]["total"],3)
        self.assertFalse(report["requested_checks_passed"])
        self.assertEqual(host.return_value.generate_with_usage.call_count,3)
        self.assertEqual([row["reported_tokens_sum"] for row in report["model_checks"]["cases"]],[7,7,7])
        self.assertNotIn("synthetic incorrect response",str(report))
        self.assertNotIn(_MODEL_CASES[0][1],str(report))

    @patch("alumicitadel.evaluation._governance",return_value=[{"case":"synthetic","status":"failed"}])
    @patch("alumicitadel.evaluation.OllamaModel")
    def test_governance_failure_prevents_model_checks(self,adapter,governance):
        report=evaluate(ollama_model="fixture")
        self.assertFalse(report["requested_checks_passed"])
        self.assertEqual(report["model_checks"]["status"],"skipped: governance checks failed")
        adapter.assert_not_called()

    def test_cli_json_and_failure_exit(self):
        out=io.StringIO()
        with redirect_stdout(out):
            main(["evaluate"])
        self.assertTrue(json.loads(out.getvalue())["requested_checks_passed"])
        with patch("alumicitadel.evaluation.evaluate",return_value={"requested_checks_passed":False}),redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as exc:
                main(["evaluate"])
        self.assertEqual(exc.exception.code,1)
