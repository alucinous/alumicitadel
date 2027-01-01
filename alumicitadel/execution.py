"""Supervised text inference. Once authorized, trusted host finalizes the task."""
from contextlib import nullcontext

class Executor:
    def __init__(self, manager, gateway, sessions, router, *, skills=None, leases=None):
        self._manager = manager
        self._gateway = gateway
        self._router = router
        self._skills = skills
        self._leases = leases

    def run(self, token, task_id):
        # Authenticate before opening any lease file, including for invalid task IDs.
        self._gateway._authorize_execution(token, task_id)
        with self._leases.claim(task_id) if self._leases is not None else nullcontext():
            return self._run_locked(token, task_id)

    def recover(self, token, task_id):
        """Mark an orphaned running task failed. Never retry or release its budget."""
        principal = self._gateway._authorize_recovery(token, task_id)
        if self._leases is None:
            raise RuntimeError("Recovery requires persistent leases")
        with self._leases.claim(task_id):
            principal = self._gateway._authorize_recovery(token, task_id)
            return self._manager.recover(task_id, principal.id)

    def _run_locked(self, token, task_id):
        principal, task = self._gateway._start_execution(token, task_id)
        try:
            if task.permission.startswith("skill."):
                if self._skills is None:
                    raise PermissionError("Skills are disabled")
                result = self._skills.invoke(task.permission, task.description)
            else:
                result = self._router.generate(principal.id, task.description, task_id=task.id, permission=task.permission)
            if not isinstance(result, str):
                raise ValueError("Expected text")
        except Exception:
            self._manager.transition(task_id, principal.id, "fail")
            raise
        self._manager.transition(task_id, principal.id, "complete", result=result)
        return result
