"""Supervised text inference. Once authorized, trusted host finalizes the task."""
class Executor:
    def __init__(self, manager, gateway, sessions, router, *, skills=None):
        self._manager = manager
        self._gateway = gateway
        self._router = router
        self._skills = skills

    def run(self, token, task_id):
        principal, task = self._gateway._start_execution(token, task_id)
        try:
            if task.permission.startswith("skill."):
                if self._skills is None:
                    raise PermissionError("Skills are disabled")
                result = self._skills.invoke(task.permission, task.description)
            else:
                result = self._router.generate(principal.id, task.description)
            if not isinstance(result, str):
                raise ValueError("Expected text")
        except Exception:
            self._manager.transition(task_id, principal.id, "fail")
            raise
        self._manager.transition(task_id, principal.id, "complete", result=result)
        return result
