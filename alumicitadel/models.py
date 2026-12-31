"""Local model adapters. Responses are text, never executable instructions."""
from dataclasses import dataclass
import json
import urllib.request

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Redirect denied")

@dataclass(frozen=True)
class ModelResponse:
    text: str
    tokens: int | None = None

class MockModel:
    def generate(self, prompt):
        if not isinstance(prompt, str) or not 1 <= len(prompt) <= 16384:
            raise ValueError("Invalid prompt")
        return "Simulated response"

class OllamaModel:
    def __init__(self, model, timeout=30):
        if not isinstance(model, str) or not model.strip() or len(model) > 128:
            raise ValueError("Invalid model")
        if type(timeout) is not int or not 1 <= timeout <= 120:
            raise ValueError("Invalid timeout")
        self.model = model
        self.timeout = timeout

    def generate(self, prompt):
        return self.generate_with_usage(prompt).text

    def generate_with_usage(self, prompt):
        if not isinstance(prompt, str) or not 1 <= len(prompt) <= 16384:
            raise ValueError("Invalid prompt")
        body = json.dumps({"model": self.model, "prompt": prompt, "stream": False,
                           "options": {"num_predict": 512}}).encode()
        req = urllib.request.Request("http://127.0.0.1:11434/api/generate", data=body,
                                     headers={"Content-Type": "application/json"}, method="POST")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
        with opener.open(req, timeout=self.timeout) as response:
            raw = response.read(1048577)
        if len(raw) > 1048576:
            raise ValueError("Response too large")
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("done") is not True or not isinstance(data.get("response"), str):
            raise ValueError("Invalid model response")
        counts = (data.get("prompt_eval_count"), data.get("eval_count"))
        tokens = sum(counts) if all(type(x) is int and 0 <= x <= 10**8 for x in counts) else None
        return ModelResponse(data["response"], tokens)

