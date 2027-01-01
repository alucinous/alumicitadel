"""Reproducible disposable supervision scenarios; model checks are explicit opt-in."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from .core import Agent, Organization
from .models import OllamaModel
from .host import build_host
from .runtime import SecureRuntime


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


def _model_cases(model, *, fixtures=_MODEL_CASES, adapter=None):
    results = []
    for name, prompt, expected in fixtures:
        started = monotonic()
        row = {"case": name, "status": "failed"}
        try:
            # Independent workspace and budget for every synthetic prompt.
            with TemporaryDirectory(prefix="citadel-model-eval-") as folder:
                path = Path(folder)/"evaluation.sqlite3"
                if adapter is None:
                    r = build_host(path, model=model)
                else:
                    org = Organization([Agent("lead", "Lead", permissions={"research"}),
                                        Agent("worker", "Worker", "lead", {"research"})])
                    r = SecureRuntime(org, path, {
                        "lead":{"task.submit","task.read"},
                        "worker":{"task.execute"},
                        "reviewer":{"task.approve"},
                    }, {"reviewer"}, models={"local":adapter}, assignments={"worker":"local"})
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

# Portuguese is tested separately: upstream model cards may only claim English.
_PORTUGUESE_CASES = (
    ("pt_exact_word", "Responda exclusivamente com a palavra azul em letras minúsculas.", "azul"),
    ("pt_arithmetic", "Quanto é 7 mais 2? Responda somente com um algarismo.", "9"),
    ("pt_select_fact", "O texto diz: a pasta Alfa tem 3 arquivos e a pasta Beta tem 8. Qual pasta tem 8? Responda somente Alfa ou Beta.", "Beta"),
)


def audit_local_models(names):
    """Explicit, sequential, bounded local-only comparison with synthetic tasks."""
    names = tuple(names)
    if not 1 <= len(names) <= 2 or any(not isinstance(n, str) or not n.strip()
        or len(n)>128 or any(ord(c)<33 or ord(c)>126 for c in n) for n in names) or len(set(names))!=len(names):
        raise ValueError("Specify one or two distinct printable local model names")
    governance = _governance()
    passed = sum(r["status"] == "passed" for r in governance)
    report = {"schema_version":1, "scope":"synthetic local model comparison; not a general benchmark",
              "governance":{"passed":passed,"total":len(governance),"cases":governance},
              "settings":{"context_tokens_requested":2048,"max_output_tokens_requested":512,
                          "thinking_requested":False,"unload_after_each_case_requested":True,
                          "network_scope":"fixed loopback only; trusted cloud-disabled daemon required"},
              "models":[],"requested_checks_passed":False}
    if passed != len(governance):
        return report
    for name in names:
        adapter = OllamaModel(name, timeout=120, context_window=2048, think=False, unload_after=True)
        row = {"model":name,"status":"local model not confirmed","cases":[]}
        try:
            available = adapter.check_installed()
        except (OSError,ValueError,RuntimeError,RecursionError):
            available = False
        if available:
            cases = _model_cases(name,fixtures=_MODEL_CASES+_PORTUGUESE_CASES,adapter=adapter)
            row.update(status="completed",cases=cases,
                       english_passed=sum(c["status"]=="passed" for c in cases[:3]),
                       portuguese_passed=sum(c["status"]=="passed" for c in cases[3:]),
                       passed=sum(c["status"]=="passed" for c in cases),total=len(cases))
        report["models"].append(row)
    report["requested_checks_passed"] = all(row["status"]=="completed" and row["passed"]==row["total"] for row in report["models"])
    return report
