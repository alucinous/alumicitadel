"""Trusted per-agent model routing with optional durable token accounting."""
from threading import Lock, RLock
from contextlib import contextmanager, nullcontext
from .resources import memory_snapshot
from .models import ModelResponse
from .execution_metrics import describe_adapter
from time import monotonic_ns

class ModelRouter:
    def __init__(self, models, assignments, budget=8192, *, ledger=None, task_routes=None, min_available_ram_mib=None, leases=None):
        if type(budget) is not int or budget < 1:
            raise ValueError("Invalid budget")
        self._models = dict(models)
        self._assignments = dict(assignments)
        self._remaining = budget
        self._ledger = ledger
        self._lock = RLock()
        if any(name not in self._models for name in self._assignments.values()):
            raise ValueError("Unknown model")
        self._task_routes = dict(task_routes or {})
        for key, name in self._task_routes.items():
            if (not isinstance(key, tuple) or len(key) != 2 or key[0] not in self._assignments
                    or not isinstance(key[1], str) or key[1].startswith("skill.") or name not in self._models):
                raise ValueError("Invalid task routing")
        if min_available_ram_mib is not None and (type(min_available_ram_mib) is not int
                or not 256 <= min_available_ram_mib <= 32768):
            raise ValueError("Invalid RAM threshold")
        self._min_available_ram_mib = min_available_ram_mib
        self._generation_slot = Lock()
        self._leases = leases

    def configuration(self):
        return {"assignments":dict(self._assignments),
                "model_labels":{alias:(getattr(adapter,"model",None) if isinstance(getattr(adapter,"model",None),str) else alias) for alias,adapter in self._models.items()},
                "task_routes":[{"agent":agent,"permission":permission,"model":model}
                               for (agent,permission),model in sorted(self._task_routes.items())],
                "min_available_ram_mib":self._min_available_ram_mib,
                "serialized_local_generation":self._min_available_ram_mib is not None,
                "automatic_fallback":False}

    @property
    def remaining(self):
        if self._ledger is not None:
            return self._ledger.remaining
        with self._lock:
            return max(0, self._remaining)

    def generate(self, agent_id, prompt, *, task_id=None, permission=None):
        if self._min_available_ram_mib is None:
            return self._generate(agent_id,prompt,task_id=task_id,permission=permission)
        if not isinstance(prompt,str) or len(prompt.encode("utf-8")) > 1200:
            raise ValueError("Low-memory profile prompt limit is 1200 UTF-8 bytes")
        with self.local_model_slot():
            return self._generate(agent_id,prompt,task_id=task_id,permission=permission)

    @contextmanager
    def local_model_slot(self):
        if self._min_available_ram_mib is None:
            raise RuntimeError("Local resource policy required")
        if not self._generation_slot.acquire(blocking=False):
            raise RuntimeError("Local model slot busy; no automatic retry")
        try:
            with self._leases.model_slot() if self._leases is not None else nullcontext():
                snapshot=memory_snapshot()
                if (snapshot.get("status") != "ok"
                        or snapshot["available_bytes"] < self._min_available_ram_mib * 1024**2):
                    raise RuntimeError("Available system memory below configured threshold or unavailable")
                yield
        finally:
            self._generation_slot.release()

    def _generate(self, agent_id, prompt, *, task_id=None, permission=None):
        if not isinstance(prompt, str) or not 1 <= len(prompt) <= 16384:
            raise ValueError("Invalid prompt")
        if agent_id not in self._assignments:
            raise PermissionError("No assigned model")
        name = self._task_routes.get((agent_id,permission),self._assignments[agent_id])
        reserve = len(prompt.encode("utf-8")) + 512
        model = self._models[name]
        metadata=describe_adapter(model,self._min_available_ram_mib) if task_id is not None and self._ledger is not None else None
        if self._ledger is not None:
            reservation = self._ledger.reserve(agent_id, name, reserve, task_id=task_id,execution_metadata=metadata)
        else:
            with self._lock:
                if reserve > self._remaining:
                    raise RuntimeError("Budget exhausted")
                self._remaining -= reserve
        started=monotonic_ns()
        try:
            method = getattr(model, "generate_plan_with_usage", None) if permission=="plan.propose" else None
            if method is None:
                method = getattr(model, "generate_with_usage", None)
            response = method(prompt) if method else ModelResponse(model.generate(prompt))
            if not isinstance(response, ModelResponse) or not isinstance(response.text, str) or len(response.text.encode("utf-8")) > 1048576:
                raise ValueError("Invalid model response")
            actual = response.tokens
            if actual is not None and (type(actual) is not int or not 0 <= actual <= 10**9):
                raise ValueError("Invalid reported usage")
        except Exception:
            if self._ledger is not None:
                self._ledger.settle(reservation, failed=True,elapsed_ms=(monotonic_ns()-started)//1_000_000 if metadata is not None else None)
            raise
        if self._ledger is not None:
            self._ledger.settle(reservation, actual,elapsed_ms=(monotonic_ns()-started)//1_000_000 if metadata is not None else None)
        elif actual is not None:
            with self._lock:
                self._remaining += reserve - actual
        return response.text
