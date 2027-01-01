import io
import json
import unittest
import urllib.error
from contextlib import redirect_stdout
from unittest.mock import patch

from alumicitadel.cli import main
from alumicitadel.nvidia_trial import probe_ultra, MODEL, ENDPOINT, _MAX_RESPONSE

def response(content="CITADEL", **changes):
    data={"model":MODEL,"choices":[{"finish_reason":"stop","message":{"role":"assistant","content":content,
          "reasoning_content":"PRIVATE_SYNTHETIC_TRACE"}}],"usage":{"prompt_tokens":20,"completion_tokens":4,"total_tokens":24}}
    data.update(changes)
    return json.dumps(data).encode()

class NvidiaTrialTests(unittest.TestCase):
    @patch("alumicitadel.nvidia_trial.urllib.request.build_opener")
    def test_explicit_confirmation_and_key_required(self, opener):
        with patch.dict("os.environ",{"NVIDIA_API_KEY":"synthetic-key"},clear=True):
            self.assertEqual(probe_ultra()["status"],"confirmation required")
        for value in ("","bad\nkey"):
            with patch.dict("os.environ",{"NVIDIA_API_KEY":value},clear=True):
                self.assertEqual(probe_ultra(confirmed=True)["status"],"credential missing or invalid")
        opener.assert_not_called()

    @patch("alumicitadel.nvidia_trial.urllib.request.build_opener")
    def test_single_fixed_request_and_sanitized_result(self, build):
        op=build.return_value
        resp=op.open.return_value.__enter__.return_value
        resp.status=200
        resp.read.return_value=response()
        with patch.dict("os.environ",{"NVIDIA_API_KEY":"synthetic-key"},clear=True):
            result=probe_ultra(confirmed=True)
        self.assertTrue(result["requested_checks_passed"])
        self.assertEqual(result["reported_total_tokens"],24)
        self.assertFalse(result["billing_or_quota_verified"])
        op.open.assert_called_once()
        req=op.open.call_args.args[0]
        self.assertEqual(req.full_url,ENDPOINT)
        payload=json.loads(req.data)
        self.assertEqual(payload["model"],MODEL)
        self.assertEqual(payload["max_tokens"],256)
        self.assertFalse(payload["stream"])
        self.assertFalse(payload["chat_template_kwargs"]["enable_thinking"])
        self.assertEqual(len(payload["messages"]),1)
        self.assertEqual(req.get_header("Authorization"),"Bearer synthetic-key")
        self.assertEqual(build.call_args.args[0].proxies,{})
        resp.read.assert_called_once_with(_MAX_RESPONSE+1)
        self.assertNotIn("synthetic-key",str(result))
        self.assertNotIn("PRIVATE_SYNTHETIC_TRACE",str(result))
        self.assertNotIn("CITADEL",str(result))

    @patch("alumicitadel.nvidia_trial.urllib.request.build_opener")
    def test_quota_or_billing_errors_are_terminal(self,build):
        for status,label in ((402,"payment or quota required"),(429,"rate or quota limited"),(401,"authentication denied")):
            op=build.return_value;op.open.reset_mock()
            op.open.side_effect=urllib.error.HTTPError(ENDPOINT,status,"private fixture",{},io.BytesIO(b"secret"))
            with patch.dict("os.environ",{"NVIDIA_API_KEY":"synthetic-key"},clear=True):
                result=probe_ultra(confirmed=True)
            self.assertEqual(result["status"],label)
            self.assertFalse(result["requested_checks_passed"])
            op.open.assert_called_once()
            self.assertNotIn("private fixture",str(result))

    @patch("alumicitadel.nvidia_trial.urllib.request.build_opener")
    def test_reject_incomplete_invalid_or_mismatched_answers(self, build):
        op=build.return_value
        resp=op.open.return_value.__enter__.return_value
        resp.status=200
        invalid=(b"x"*(_MAX_RESPONSE+1),b'{"model":"a","model":"b"}',
                 response(model="different"),response(usage={"prompt_tokens":1,"completion_tokens":257,"total_tokens":258}),
                 response(choices=[{"finish_reason":"length","message":{"role":"assistant","content":"CITADEL"}}]),
                 response(choices=[{"finish_reason":"stop","message":{"role":"assistant","content":"CITADEL","tool_calls":[{"id":"x"}]}}]),
                 response(content=""))
        with patch.dict("os.environ",{"NVIDIA_API_KEY":"synthetic-key"},clear=True):
            for raw in invalid:
                op.open.reset_mock();resp.read.return_value=raw
                result=probe_ultra(confirmed=True)
                self.assertFalse(result["requested_checks_passed"])
                self.assertEqual(result["status"],"transport or response rejected")
                op.open.assert_called_once()
            resp.read.return_value=response("different answer")
            self.assertEqual(probe_ultra(confirmed=True)["status"],"output mismatch")

    @patch("alumicitadel.nvidia_trial.urllib.request.build_opener")
    def test_cli_default_never_sends(self, build):
        out=io.StringIO()
        with redirect_stdout(out),self.assertRaises(SystemExit) as error:
            main(["nvidia-trial"])
        self.assertEqual(error.exception.code,1)
        self.assertFalse(json.loads(out.getvalue())["request_attempted"])
        build.assert_not_called()
