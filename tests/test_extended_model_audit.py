import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from alumicitadel.cli import main
from alumicitadel.evaluation import (
    _grade, _MODEL_CASES, _PORTUGUESE_CASES, _EXTENDED_CASES, audit_local_models,
)
from alumicitadel.models import ModelResponse, OllamaModel
from alumicitadel.resources import memory_snapshot


class ExtendedAuditTests(unittest.TestCase):
    def test_literal_mismatch_diagnostics_do_not_relax_exact_gate(self):
        self.assertEqual(_grade(" Beta\n", "Beta"), ("passed", None))
        self.assertEqual(_grade("A resposta é Beta.", "Beta"), ("mismatch", "expected_literal_present_nonexact"))
        self.assertEqual(_grade("Alfa", "Beta"), ("mismatch", "expected_literal_absent"))
        self.assertEqual(_grade("Betamax", "Beta"), ("mismatch", "expected_literal_absent"))

    def test_strict_json_shape_values_and_duplicate_rejection(self):
        expected = {"n": 1, "flag": False}
        self.assertEqual(_grade(' { "flag": false, "n": 1 } ', expected), ("passed", None))
        for value, reason in (
            ('{"n":true,"flag":false}', "json_shape_or_type"),
            ('{"n":1.0,"flag":false}', "json_shape_or_type"),
            ('{"n":2,"flag":false}', "json_value"),
            ('{"n":1,"flag":false,"extra":0}', "json_shape_or_type"),
            ('{"n":1,"n":1,"flag":false}', "invalid_json"),
            ('{"n":NaN,"flag":false}', "invalid_json"),
            ('```json\n{"n":1,"flag":false}\n```', "invalid_json"),
            ('[1,false]', "json_shape_or_type"),
        ):
            with self.subTest(value=value):
                self.assertEqual(_grade(value, expected), ("mismatch", reason))

    @patch("alumicitadel.evaluation.memory_snapshot", return_value={"status":"ok","total_bytes":4096,"available_bytes":2048})
    @patch("alumicitadel.evaluation.OllamaModel")
    def test_extended_runs_all_cases_and_keeps_report_sanitized(self, cls, memory):
        adapter = cls.return_value
        adapter.check_installed.return_value = True
        adapter.last_metrics = {"total_duration":1000,"load_duration":500,
                                "prompt_eval_duration":100,"eval_duration":200,
                                "prompt_eval_count":10,"eval_count":4}
        fixtures = _MODEL_CASES + _PORTUGUESE_CASES + _EXTENDED_CASES
        answers = {p: e if isinstance(e, str) else json.dumps(e) for _, p, e in fixtures}
        answers[_PORTUGUESE_CASES[-1][1]] = "Beta -- unexpected extra fixture text"
        adapter.generate_with_usage.side_effect = lambda p: ModelResponse(answers[p],14)
        report = audit_local_models(["fixture"], extended=True)
        self.assertEqual(report["schema_version"],2)
        self.assertEqual(report["suite"],"extended-pt-json-v1")
        self.assertFalse(report["requested_checks_passed"])
        model = report["models"][0]
        self.assertEqual((model["total"],model["passed"],model["english_passed"],model["portuguese_passed"]), (12,11,3,8))
        self.assertEqual((model["structured_passed"],model["structured_total"],model["portuguese_total"]),(3,3,9))
        self.assertEqual(model["cases"][5]["mismatch_kind"],"expected_literal_present_nonexact")
        self.assertEqual(model["cases"][0]["ollama_metrics"]["load_duration"],500)
        self.assertEqual(memory.call_count,24)
        self.assertEqual(adapter.generate_with_usage.call_count,12)
        self.assertNotIn("unexpected extra fixture text",str(report))
        self.assertNotIn(_EXTENDED_CASES[0][1],str(report))

    @patch("alumicitadel.evaluation._governance", return_value=[{"case":"fixture","status":"failed"}])
    @patch("alumicitadel.evaluation.OllamaModel")
    def test_extended_governance_gate_no_request(self, cls, governance):
        report = audit_local_models(["fixture"],extended=True)
        self.assertFalse(report["requested_checks_passed"])
        self.assertEqual(report["models"],[])
        cls.assert_not_called()

    def test_cli_extended_flag_keeps_strict_exit(self):
        with patch("alumicitadel.evaluation.audit_local_models",return_value={"requested_checks_passed":False}) as call, redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as exc:
                main(["audit-models","--ollama-model","fixture","--extended"])
        self.assertEqual(exc.exception.code,1)
        call.assert_called_once_with(["fixture"],extended=True)

    @patch("alumicitadel.models.urllib.request.build_opener")
    def test_provider_metrics_bounded_optional_and_reset_on_failure(self, build):
        response = build.return_value.open.return_value.__enter__.return_value
        inventory = b'{"models":[{"name":"fixture"}]}'
        response.read.side_effect = [inventory,json.dumps({
            "done":True,"response":"ok","prompt_eval_count":9,"eval_count":4,
            "total_duration":1000,"load_duration":500,"prompt_eval_duration":False,
            "eval_duration":-1}).encode(),inventory,b'{"done":false}']
        adapter = OllamaModel("fixture")
        self.assertEqual(adapter.generate_with_usage("test"),ModelResponse("ok",13))
        self.assertEqual(adapter.last_metrics,{"total_duration":1000,"load_duration":500,
            "prompt_eval_duration":None,"eval_duration":None,"prompt_eval_count":9,"eval_count":4})
        with self.assertRaises(ValueError):
            adapter.generate_with_usage("test")
        self.assertIsNone(adapter.last_metrics)


class MemorySnapshotTests(unittest.TestCase):
    @patch("alumicitadel.resources.platform.system",return_value="Windows")
    @patch("alumicitadel.resources._windows_memory",return_value=(1000,400))
    def test_windows_snapshot(self, query, system):
        self.assertEqual(memory_snapshot(),{"status":"ok","total_bytes":1000,"available_bytes":400})

    @patch("alumicitadel.resources.platform.system",return_value="Linux")
    @patch("alumicitadel.resources._linux_memory",return_value=(100,101))
    def test_invalid_memory_unknown(self, query, system):
        self.assertEqual(memory_snapshot(),{"status":"unavailable"})
        query.side_effect=OSError
        self.assertEqual(memory_snapshot(),{"status":"unavailable"})

    def test_actual_platform_snapshot_is_bounded(self):
        data = memory_snapshot()
        self.assertIn(data["status"],("ok","unavailable","unsupported"))
        if data["status"] == "ok":
            self.assertGreater(data["total_bytes"],0)
            self.assertGreaterEqual(data["total_bytes"],data["available_bytes"])
