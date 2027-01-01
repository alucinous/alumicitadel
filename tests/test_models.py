import json
import unittest
from unittest.mock import patch, MagicMock
from alumicitadel.models import MockModel, OllamaModel, _NoRedirect

class ModelTests(unittest.TestCase):
    def test_mock(self):
        self.assertEqual(MockModel().generate("hello"), "Simulated response")
        with self.assertRaises(ValueError):
            MockModel().generate("")

    def test_local_request(self):
        with patch("alumicitadel.models.urllib.request.build_opener") as build:
            opener = build.return_value
            response = opener.open.return_value.__enter__.return_value
            response.read.side_effect = [b'{"models":[{"name":"qwen2.5:3b"}]}', b'{"done":true,"response":"hello"}']
            self.assertEqual(OllamaModel("qwen2.5:3b").generate("test"), "hello")
            req = opener.open.call_args.args[0]
            self.assertEqual(req.full_url, "http://127.0.0.1:11434/api/generate")
            self.assertFalse(json.loads(req.data)["stream"])

    def test_bad_response(self):
        with patch("alumicitadel.models.urllib.request.build_opener") as build:
            build.return_value.open.return_value.__enter__.return_value.read.side_effect = [
                b'{"models":[{"name":"test"}]}', b'{"done":false}']
            with self.assertRaises(ValueError):
                OllamaModel("test").generate("hello")

    def test_redirect_denied(self):
        with self.assertRaises(ValueError):
            _NoRedirect().redirect_request(None,None,302,"",{}, "http://example.com")

