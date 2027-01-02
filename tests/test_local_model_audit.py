import unittest
import json
from unittest.mock import patch
from alumicitadel.evaluation import audit_local_models, _MODEL_CASES, _PORTUGUESE_CASES
from alumicitadel.models import OllamaModel, ModelResponse

class LocalModelAuditTests(unittest.TestCase):
    @patch("alumicitadel.models.urllib.request.build_opener")
    def test_explicit_small_context_discard_thinking_and_unload(self, build):
        op=build.return_value
        res=op.open.return_value.__enter__.return_value
        res.read.side_effect=[b'{"models":[{"name":"fixture"}]}',
            b'{"done":true,"done_reason":"stop","response":"ok","thinking":"not final","prompt_eval_count":9,"eval_count":4}']
        adapter=OllamaModel("fixture",context_window=2048,think=False,unload_after=True)
        result=adapter.generate_with_usage("test")
        self.assertEqual(result,ModelResponse("ok",13))
        data=json.loads(op.open.call_args.args[0].data)
        self.assertEqual(data["options"],{"num_predict":512,"num_ctx":2048})
        self.assertIs(data["think"],False)
        self.assertEqual(data["keep_alive"],0)

    @patch("alumicitadel.models.urllib.request.build_opener")
    def test_blank_and_explicit_truncation_rejected(self,build):
        res=build.return_value.open.return_value.__enter__.return_value
        for payload in ({"done":True,"response":" ","thinking":"not final"},
                        {"done":True,"response":"partial","done_reason":"length"}):
            res.read.side_effect=[b'{"models":[{"name":"fixture"}]}',json.dumps(payload).encode()]
            with self.assertRaises(ValueError):
                OllamaModel("fixture").generate("test")
        for opts in ({"context_window":999},{"context_window":True},{"think":1},{"unload_after":"yes"}):
            with self.assertRaises(ValueError):
                OllamaModel("fixture",**opts)

    @patch("alumicitadel.models.urllib.request.build_opener")
    def test_nonfinal_stop_and_error_are_rejected(self,build):
        res=build.return_value.open.return_value.__enter__.return_value
        for payload in ({"done":True,"response":"partial","done_reason":"load"},
                        {"done":True,"response":"partial","done_reason":"unknown"},
                        {"done":True,"response":"partial","error":"synthetic"}):
            res.read.side_effect=[b'{"models":[{"name":"fixture"}]}',json.dumps(payload).encode()]
            adapter=OllamaModel("fixture")
            with self.assertRaises(ValueError):adapter.generate("test")
            self.assertIsNone(adapter.last_metrics)

    @patch("alumicitadel.models.urllib.request.build_opener")
    def test_opt_in_deterministic_sampling_and_distinct_metadata(self,build):
        from alumicitadel.execution_metrics import describe_adapter
        res=build.return_value.open.return_value.__enter__.return_value
        res.read.side_effect=[b'{"models":[{"name":"fixture"}]}',
                              b'{"done":true,"done_reason":"stop","response":"ok"}']
        adapter=OllamaModel("fixture",deterministic=True)
        adapter.generate("test")
        payload=json.loads(build.return_value.open.call_args.args[0].data)
        self.assertEqual(payload["options"],{"num_predict":512,"temperature":0,"seed":42})
        self.assertNotEqual(describe_adapter(adapter,None)["settings_sha256"],
                            describe_adapter(OllamaModel("fixture"),None)["settings_sha256"])
        with self.assertRaises(ValueError):OllamaModel("fixture",deterministic=1)

    @patch("alumicitadel.evaluation.OllamaModel")
    def test_two_models_bilingual_comparison_scoped_reports(self,cls):
        adapter=cls.return_value
        adapter.check_installed.return_value=True
        answers={p:e for _,p,e in _MODEL_CASES+_PORTUGUESE_CASES}
        adapter.generate_with_usage.side_effect=lambda p:ModelResponse(answers[p],20)
        report=audit_local_models(["first:1","second:1"])
        self.assertTrue(report["requested_checks_passed"])
        self.assertEqual([r["portuguese_passed"] for r in report["models"]],[3,3])
        self.assertEqual([r["english_passed"] for r in report["models"]],[3,3])
        self.assertEqual(adapter.generate_with_usage.call_count,12)
        self.assertEqual(cls.call_args.kwargs["context_window"],2048)
        self.assertFalse(cls.call_args.kwargs["think"])
        self.assertNotIn(_PORTUGUESE_CASES[0][1],str(report))

    @patch("alumicitadel.evaluation.OllamaModel")
    def test_unconfirmed_local_never_generates_no_duplicate_or_unbounded_models(self,cls):
        cls.return_value.check_installed.return_value=False
        self.assertFalse(audit_local_models(["fixture"])["requested_checks_passed"])
        cls.return_value.generate_with_usage.assert_not_called()
        for names in ([],["x","x"],["a","b","c"],["a\n"]):
            with self.assertRaises(ValueError):audit_local_models(names)

    @patch("alumicitadel.models.urllib.request.build_opener")
    def test_explicit_cloud_tags_never_contact_daemon(self,build):
        for name in ("nemotron-3-ultra:cloud","other:120b-cloud"):
            adapter=OllamaModel(name)
            self.assertFalse(adapter.check_installed())
            with self.assertRaises(RuntimeError):adapter.generate("synthetic")
        build.assert_not_called()

    @patch("alumicitadel.models.urllib.request.build_opener")
    def test_ambiguous_alias_and_duplicate_inventory_are_fail_closed(self,build):
        op=build.return_value
        res=op.open.return_value.__enter__.return_value
        res.read.return_value=b'{"models":[{"name":"fixture","model":"other:cloud"}]}'
        self.assertFalse(OllamaModel("fixture").check_installed())
        res.read.return_value=b'{"models":[{"name":"fixture","remote_host":"x","remote_host":""}]}'
        with self.assertRaises(ValueError):
            OllamaModel("fixture").check_installed()
        self.assertTrue(all(call.args[0].get_method()=="GET" for call in op.open.call_args_list))
