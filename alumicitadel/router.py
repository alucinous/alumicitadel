"""Trusted per-agent model routing with optional durable token accounting."""
from threading import RLock
from .models import ModelResponse

class ModelRouter:
    def __init__(self, models, assignments, budget=8192, *, ledger=None):
        if type(budget) is not int or budget < 1:
            raise ValueError("Invalid budget")
        self._models = dict(models)
        self._assignments = dict(assignments)
        self._remaining = budget
        self._ledger = ledger
        self._lock = RLock()
        if any(name not in self._models for name in self._assignments.values()):
            raise ValueError("Unknown model")

    @property
    def remaining(self):
        if self._ledger is not None:
            return self._ledger.remaining
        with self._lock:
            return max(0, self._remaining)

    def generate(self, agent_id, prompt, *, task_id=None):
        if not isinstance(prompt, str) or not 1 <= len(prompt) <= 16384:
            raise ValueError("Invalid prompt")
        if agent_id not in self._assignments:
            raise PermissionError("No assigned model")
        name = self._assignments[agent_id]
        reserve = len(prompt.encode("utf-8")) + 512
        if self._ledger is not None:
            reservation = self._ledger.reserve(agent_id, name, reserve, task_id=task_id)
        else:
            with self._lock:
                if reserve > self._remaining:
                    raise RuntimeError("Budget exhausted")
                self._remaining -= reserve
        model = self._models[name]
        try:
            method = getattr(model, "generate_with_usage", None)
            response = method(prompt) if method else ModelResponse(model.generate(prompt))
            if not isinstance(response, ModelResponse) or not isinstance(response.text, str) or len(response.text.encode("utf-8")) > 1048576:
                raise ValueError("Invalid model response")
            actual = response.tokens
            if actual is not None and (type(actual) is not int or not 0 <= actual <= 10**9):
                raise ValueError("Invalid reported usage")
        except Exception:
            if self._ledger is not None:
                self._ledger.settle(reservation, failed=True)
            raise
        if self._ledger is not None:
            self._ledger.settle(reservation, actual)
        elif actual is not None:
            with self._lock:
                self._remaining += reserve - actual
        return response.text
