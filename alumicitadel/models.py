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
    def __init__(self, model, timeout=30, *, port=11434):
        if not isinstance(model, str) or not model.strip() or len(model) > 128:
            raise ValueError("Invalid model")
        if type(timeout) is not int or not 1 <= timeout <= 120:
            raise ValueError("Invalid timeout")
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("Invalid local port")
        self.model = model
        self.timeout = timeout
        self._base = f"http://127.0.0.1:{port}"
    
    def _request(self, path, body=None):
        req = urllib.request.Request(self._base + path, data=body,
                                     headers={"Content-Type": "application/json"}, method="POST" if body is not None else "GET")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
        with opener.open(req, timeout=self.timeout) as response:
            raw = response.read(1048577)
        if len(raw) > 1048576:
            raise ValueError("Response too large")
        return json.loads(raw)

    def check_installed(self):
        """Read-only inventory check. Does not pull or run a model."""
        data = self._request("/api/tags")
        if not isinstance(data,dict) or not isinstance(data.get("models"),list):
            raise ValueError("Invalid model inventory")
        matches = [row for row in data["models"] if isinstance(row,dict)
                   and self.model in (row.get("name"),row.get("model"))]
        # Recent inventories may advertise remote model stubs.
        # The daemon must still be trusted and configured for offline use.
        return len(matches) == 1 and all(matches[0].get(key) in (None,"")
                                         for key in ("remote_model","remote_host"))

    def generate(self, prompt):
        return self.generate_with_usage(prompt).text

    def generate_with_usage(self, prompt):
        if not isinstance(prompt, str) or not 1 <= len(prompt) <= 16384:
            raise ValueError("Invalid prompt")
        if not self.check_installed():
            raise RuntimeError("Local model inventory did not confirm an unambiguous non-remote entry")
        body = json.dumps({"model": self.model, "prompt": prompt, "stream": False,
                           "options": {"num_predict": 512}}).encode()
        data = self._request("/api/generate", body)
        if not isinstance(data, dict) or data.get("done") is not True or not isinstance(data.get("response"), str):
            raise ValueError("Invalid model response")
        counts = (data.get("prompt_eval_count"), data.get("eval_count"))
        tokens = sum(counts) if all(type(x) is int and 0 <= x <= 10**8 for x in counts) else None
        return ModelResponse(data["response"], tokens)

