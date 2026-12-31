"""Authenticated task facade. Keep manager and session provisioning trusted."""
class TaskGateway:
    def __init__(self, manager, sessions, approvers):
        self._manager = manager
        self._sessions = sessions
        self._approvers = frozenset(approvers)

    def submit(self, token, recipient, permission, description):
        principal = self._sessions.authenticate(token)
        if principal.kind != "agent":
            raise PermissionError("Agent session required")
        return self._manager.submit(principal.id, recipient, permission, description)

    def transition(self, token, task_id, action):
        principal = self._sessions.authenticate(token)
        task = self._manager.get(task_id)
        if action in ("approve", "reject"):
            if principal.kind != "human" or principal.id not in self._approvers or principal.id in (task.sender, task.recipient):
                raise PermissionError("Independent human approval required")
            return self._manager.transition(task_id, task.sender, action, approved_by=principal.id)
        if principal.kind != "agent":
            raise PermissionError("Agent session required")
        return self._manager.transition(task_id, principal.id, action)
