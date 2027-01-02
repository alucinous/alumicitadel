"""Local model adapters. Responses are text, never executable instructions."""
from dataclasses import dataclass
import json
import urllib.request

def _unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate model response field")
    return result

def _reject_constant(_):
    raise ValueError("Non-finite model response number")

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
    def __init__(self, model, timeout=30, *, port=11434, context_window=None, think=None, unload_after=False, deterministic=False):
        if not isinstance(model, str) or not model.strip() or len(model) > 128:
            raise ValueError("Invalid model")
        if type(timeout) is not int or not 1 <= timeout <= 120:
            raise ValueError("Invalid timeout")
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("Invalid local port")
        if context_window is not None and (type(context_window) is not int or not 1024 <= context_window <= 8192):
            raise ValueError("Invalid explicit context window")
        if think is not None and type(think) is not bool:
            raise ValueError("Invalid thinking option")
        if type(unload_after) is not bool:
            raise ValueError("Invalid unload option")
        if type(deterministic) is not bool:
            raise ValueError("Invalid deterministic option")
        self.deterministic = deterministic
        self.context_window = context_window
        self.think = think
        self.unload_after = unload_after
        self.model = model
        self.timeout = timeout
        self._base = f"http://127.0.0.1:{port}"
        self.last_metrics = None
    
    def _request(self, path, body=None):
        req = urllib.request.Request(self._base + path, data=body,
                                     headers={"Content-Type": "application/json"}, method="POST" if body is not None else "GET")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
        with opener.open(req, timeout=self.timeout) as response:
            raw = response.read(1048577)
        if len(raw) > 1048576:
            raise ValueError("Response too large")
        return json.loads(raw, object_pairs_hook=_unique_fields, parse_constant=_reject_constant)

    def check_installed(self):
        """Read-only inventory check. Does not pull or run a model."""
        # Cloud-tagged aliases are explicitly out of scope even if a legacy
        # daemon inventory lacks remote metadata.
        tag = self.model.rsplit(":",1)[1].lower() if ":" in self.model else ""
        if tag == "cloud" or tag.endswith("-cloud"):
            return False
        data = self._request("/api/tags")
        if not isinstance(data,dict) or not isinstance(data.get("models"),list):
            raise ValueError("Invalid model inventory")
        matches = [row for row in data["models"] if isinstance(row,dict)
                   and self.model in (row.get("name"),row.get("model"))]
        # Recent inventories may advertise remote model stubs.
        # The daemon must still be trusted and configured for offline use.
        if len(matches) != 1:
            return False
        row = matches[0]
        return (all(row.get(key) in (None,"",self.model) for key in ("name","model"))
                and all(row.get(key) in (None,"") for key in ("remote_model","remote_host")))

    def generate(self, prompt):
        return self.generate_with_usage(prompt).text

    def generate_with_usage(self, prompt):
        return self._generate_with_usage(prompt)

    def generate_plan_with_usage(self, prompt):
        """Request constrained JSON for an explicitly approved planning task."""
        return self._generate_with_usage(prompt, structured_plan=True)

    def _generate_with_usage(self, prompt, *, structured_plan=False):
        # Most recent successful request only; never carry metrics across failures.
        self.last_metrics = None
        if not isinstance(prompt, str) or not 1 <= len(prompt) <= 16384:
            raise ValueError("Invalid prompt")
        if not self.check_installed():
            raise RuntimeError("Local model inventory did not confirm an unambiguous non-remote entry")
        payload = {"model": self.model, "prompt": prompt, "stream": False,
                   "options": {"num_predict": 512}}
        if self.deterministic:
            # Explicit trusted experiment setting; no guarantee of reproducibility
            # across versions, devices or mutable model tags.
            payload["options"].update(temperature=0,seed=42)
        if structured_plan:
            # Fixed host-owned schema, never supplied by an agent or model.
            # The importer still validates the exact per-request allowlist,
            # graph, size, and permissions independently.
            payload["format"]={"type":"object","additionalProperties":False,
                "required":["steps"],"properties":{"steps":{"type":"array","minItems":1,"maxItems":3,
                    "items":{"type":"object","additionalProperties":False,
                        "required":["id","assignment","description","depends_on"],
                        "properties":{"id":{"type":"string"},"assignment":{"type":"string","enum":["A"+str(i) for i in range(1,17)]},
                            "description":{"type":"string"},"depends_on":{"type":"array","items":{"type":"string"}}}}}}}
            payload["options"]["temperature"]=0
        if self.context_window is not None:
            payload["options"]["num_ctx"] = self.context_window
        if self.think is not None:
            payload["think"] = self.think
        if self.unload_after:
            payload["keep_alive"] = 0
        data = self._request("/api/generate", json.dumps(payload).encode())
        if not isinstance(data, dict) or data.get("done") is not True or not isinstance(data.get("response"), str):
            raise ValueError("Invalid model response")
        # The separate thinking field is never a task result. Empty or
        # explicitly truncated final answers must not become completed tasks.
        if not data["response"].strip() or data.get("done_reason") not in (None,"stop") or "error" in data:
            raise ValueError("Incomplete final model response")
        counts = (data.get("prompt_eval_count"), data.get("eval_count"))
        tokens = sum(counts) if all(type(x) is int and 0 <= x <= 10**8 for x in counts) else None
        # Ollama reports durations in nanoseconds; missing/invalid values
        # remain unknown rather than becoming zero. These are advisory only.
        self.last_metrics = {
            key: data[key] if type(data.get(key)) is int and 0 <= data[key] <= maximum else None
            for key, maximum in (
                ("total_duration", 10**15), ("load_duration", 10**15),
                ("prompt_eval_duration", 10**15), ("eval_duration", 10**15),
                ("prompt_eval_count", 10**8), ("eval_count", 10**8),
            )
        }
        return ModelResponse(data["response"], tokens)

