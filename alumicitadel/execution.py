"""Supervised text-only execution through authenticated task transitions."""
class Executor:
    def __init__(self, manager, gateway, sessions, router):
        self._manager = manager
        self._gateway = gateway
        self._sessions = sessions
        self._router = router

    def run(self, token, task_id):
        principal = self._sessions.authenticate(token)
        task = self._manager.get(task_id)
        self._gateway.transition(token, task_id, "start")
        try:
            result = self._router.generate(principal.id, task.description)
            if not isinstance(result, str):
                raise ValueError("Expected text")
        except Exception:
            self._gateway.transition(token, task_id, "fail")
            raise
        self._gateway.transition(token, task_id, "complete")
        return result
