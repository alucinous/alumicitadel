"""Trusted model selection and conservative per-process request budgets."""
from threading import RLock

class ModelRouter:
    def __init__(self, models, assignments, budget=8192):
        if type(budget) is not int or budget < 1:
            raise ValueError("Invalid budget")
        self._models = dict(models)
        self._assignments = dict(assignments)
        self._remaining = budget
        self._lock = RLock()
        if any(name not in self._models for name in self._assignments.values()):
            raise ValueError("Unknown model")

    @property
    def remaining(self):
        with self._lock:
            return self._remaining

    def generate(self, agent_id, prompt):
        if not isinstance(prompt, str) or not 1 <= len(prompt) <= 16384:
            raise ValueError("Invalid prompt")
        if agent_id not in self._assignments:
            raise PermissionError("No assigned model")
        # Conservative byte-based input estimate plus configured output allowance.
        # This is not provider-reported token accounting.
        reserve = len(prompt.encode("utf-8")) + 512
        with self._lock:
            if reserve > self._remaining:
                raise RuntimeError("Budget exhausted")
            self._remaining -= reserve
        return self._models[self._assignments[agent_id]].generate(prompt)
