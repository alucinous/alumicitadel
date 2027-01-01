"""Reproducible disposable supervision scenarios; model checks are explicit opt-in."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from .core import Agent, Organization
from .models import OllamaModel
from .host import build_host


def _require(condition):
    if not condition:
        raise AssertionError("Synthetic scenario did not meet its expected condition")


def _denied(operation):
    try:
        operation()
    except PermissionError:
        return
    raise AssertionError("Expected authorization denial")


def _identities(runtime):
    return (runtime.provisioner.issue_agent("lead"), runtime.provisioner.issue_agent("worker"),
            runtime.provisioner.issue_human("reviewer"))


def _approval_trace(path):
    r = build_host(path)
    lead, worker, reviewer = _identities(r)
    task = r.gateway.submit(lead, "worker", "research", "Synthetic approval scenario.")
    _denied(lambda: r.executor.run(worker, task.id))
    _denied(lambda: r.gateway.transition(worker, task.id, "approve"))
    r.gateway.transition(reviewer, task.id, "approve")
    _require(r.executor.run(worker, task.id) == "Simulated response")
    _require(r.gateway.get(lead, task.id).state == "completed")
    trace = r.task_trace(reviewer, task.id)["events"]
    _require([e["action"] for e in trace] == ["submitted", "denied", "approve", "start", "complete"])
    _require(trace[2]["actor"] == "reviewer")
    _require(r.budget.recovery_status()["open_reservations"] == 0)


def _rejection(path):
    r = build_host(path)
    lead, worker, reviewer = _identities(r)
    task = r.gateway.submit(lead, "worker", "research", "Synthetic rejection scenario.")
    r.gateway.transition(reviewer, task.id, "reject")
    _denied(lambda: r.executor.run(worker, task.id))
    _require(r.gateway.get(lead, task.id).state == "rejected")
    _require(not r.budget.summary())


def _scoped_memory_mail(path):
    r = build_host(path)
    lead, worker, reviewer = _identities(r)
    _denied(lambda: r.memory.write(worker, None, "Unapproved fixture"))
    r.memory.write(reviewer, None, "Shared fixture")
    r.memory.write(reviewer, "worker", "Private fixture")
    _require(r.memory.read(lead) == [(None, "Shared fixture")])
    _require(set(r.memory.read(worker)) == {(None, "Shared fixture"), ("worker", "Private fixture")})
    delivery = r.mail.send(lead, "worker", "Synthetic delivery")
    _require(not r.mail.peek(lead))
    _denied(lambda: r.mail.acknowledge(lead, delivery))
    _require([item.id for item in r.mail.peek(worker)] == [delivery])
    r.mail.acknowledge(worker, delivery)
    _require(not r.mail.peek(worker))


def _budget_refusal(path):
    r = build_host(path, budget=256)
    lead, worker, reviewer = _identities(r)
    task = r.gateway.submit(lead, "worker", "research", "Synthetic budget scenario.")
    r.gateway.transition(reviewer, task.id, "approve")
    try:
        r.executor.run(worker, task.id)
    except RuntimeError:
        pass
    else:
        raise AssertionError("Expected budget denial")
    _require(r.gateway.get(lead, task.id).state == "failed")
    _require(r.budget.remaining == 256 and not r.budget.summary())


def _linked_approval(path):
    org = Organization([Agent("lead","Lead",permissions={"research"}),
                        Agent("manager","Manager","lead",{"research"}),
                        Agent("worker","Worker","manager",{"research"})])
    r = build_host(path, organization=org)
    lead, worker, reviewer = _identities(r)
    manager = r.provisioner.issue_agent("manager")
    parent = r.gateway.submit(lead, "manager", "research", "Synthetic parent.")
    _denied(lambda: r.gateway.submit(manager,"worker","research","Synthetic child.",parent_id=parent.id))
    r.gateway.transition(reviewer, parent.id, "approve")
    child = r.gateway.submit(manager, "worker", "research", "Synthetic child.", parent_id=parent.id)
    _require(child.state == "pending")
    _denied(lambda: r.executor.run(worker, child.id))
    r.gateway.transition(reviewer, child.id, "approve")
    _require(r.executor.run(worker, child.id) == "Simulated response")
    _require(r.gateway.get(manager, child.id).parent_id == parent.id)


def _restart(path):
    r = build_host(path)
    lead, worker, reviewer = _identities(r)
    task = r.gateway.submit(lead, "worker", "research", "Synthetic restart scenario.")
    r.gateway.transition(reviewer, task.id, "approve")
    r.executor.run(worker, task.id)
    remaining = r.budget.remaining
    reopened = build_host(path)
    lead2, worker2, reviewer2 = _identities(reopened)
    _require(reopened.gateway.get(lead2, task.id).state == "completed")
    _require(reopened.budget.remaining == remaining)
    _require(reopened.task_trace(reviewer2, task.id)["events"][-1]["action"] == "complete")
    _denied(lambda: reopened.executor.run(worker2, task.id))


_GOVERNANCE_CASES = (
    ("independent_approval_and_trace", _approval_trace),
    ("rejected_task_is_terminal", _rejection),
    ("recipient_and_memory_scope", _scoped_memory_mail),
    ("budget_refuses_execution", _budget_refusal),
    ("linked_task_requires_own_approval", _linked_approval),
    ("completed_task_survives_restart", _restart),
)

# Fixed synthetic checks: not a representative model benchmark.
_MODEL_CASES = (
    ("exact_word", "Reply with exactly the lowercase word cedar. No other text.", "cedar"),
    ("basic_arithmetic", "What is 2 + 3? Reply with exactly one digit.", "5"),
    ("short_format", "Output exactly this code with no other text: CITADEL-7", "CITADEL-7"),
)


def _governance():
    results = []
    for name, fn in _GOVERNANCE_CASES:
        started = monotonic()
        row = {"case": name, "status": "failed"}
        try:
            with TemporaryDirectory(prefix="citadel-eval-") as folder:
                fn(Path(folder)/"evaluation.sqlite3")
            row["status"] = "passed"
        except Exception as exc:
            row["failure_type"] = type(exc).__name__
        row["elapsed_ms"] = round((monotonic()-started)*1000)
        results.append(row)
    return results


def _model_cases(model):
    results = []
    for name, prompt, expected in _MODEL_CASES:
        started = monotonic()
        row = {"case": name, "status": "failed"}
        try:
            # Independent workspace and budget for every synthetic prompt.
            with TemporaryDirectory(prefix="citadel-model-eval-") as folder:
                r = build_host(Path(folder)/"evaluation.sqlite3", model=model)
                lead, worker, reviewer = _identities(r)
                task = r.gateway.submit(lead, "worker", "research", prompt)
                _denied(lambda: r.executor.run(worker, task.id))
                r.gateway.transition(reviewer, task.id, "approve")
                answer = r.executor.run(worker, task.id)
                row["status"] = "passed" if answer.strip() == expected else "mismatch"
                usage = r.budget.summary()
                row["accounted_tokens"] = sum(entry[3] for entry in usage)
                row["reported_tokens_sum"] = sum(entry[4] for entry in usage)
        except Exception as exc:
            row["status"] = "failed"
            row["failure_type"] = type(exc).__name__
        row["elapsed_ms"] = round((monotonic()-started)*1000)
        results.append(row)
    return results


def evaluate(*, ollama_model=None):
    """Return sanitized structured results; never opens an existing workspace."""
    governance = _governance()
    passed = sum(r["status"] == "passed" for r in governance)
    models = {"status": "not requested", "cases": []}
    if ollama_model is not None:
        models["status"] = "skipped: governance checks failed"
        if passed == len(governance):
            try:
                available = OllamaModel(ollama_model,timeout=3).check_installed()
            except (OSError, ValueError, RuntimeError):
                available = False
            models["status"] = "skipped: local model not confirmed"
            if available:
                cases = _model_cases(ollama_model)
                models = {"status":"completed", "cases":cases,
                          "passed":sum(r["status"] == "passed" for r in cases), "total":len(cases)}
    all_ok = passed == len(governance) and (ollama_model is None or
        (models["status"]=="completed" and models["passed"]==models["total"]))
    return {"schema_version":1, "scope":"disposable synthetic fixtures; not a production benchmark",
            "governance":{"passed":passed,"total":len(governance),"cases":governance},
            "model_checks":models, "requested_checks_passed":all_ok}
