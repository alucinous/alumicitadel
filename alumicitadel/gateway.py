"""Authenticated task facade. Internal objects must remain in a trusted process."""
from .tasks import Event

class TaskGateway:
    def __init__(self, manager, sessions, approvers, security_audit=None, policy=None):
        self._manager = manager
        self._sessions = sessions
        self._approvers = frozenset(approvers)
        self._security_audit = security_audit
        self._policy = policy

    def _deny(self, actor, reason):
        if self._security_audit is not None:
            self._security_audit.append(Event("security", actor, reason))
        raise PermissionError("Operation denied")

    def _authenticate(self, token):
        try:
            return self._sessions.authenticate(token)
        except PermissionError:
            self._deny("anonymous", "authentication_denied")

    def _require(self, principal, operation):
        if self._policy is not None:
            try:
                self._policy.require(principal, operation)
            except PermissionError:
                self._deny(principal.id, 'policy_denied')

    def submit(self, token, recipient, permission, description):
        principal = self._authenticate(token)
        self._require(principal, "task.submit")
        if principal.kind != "agent":
            self._deny(principal.id, "submission_denied")
        try:
            return self._manager.submit(principal.id, recipient, permission, description)
        except PermissionError:
            self._deny(principal.id, "submission_denied")

    def transition(self, token, task_id, action):
        principal = self._authenticate(token)
        if action not in ('approve', 'reject', 'start', 'complete', 'fail'):
            self._deny(principal.id, 'transition_denied')
        self._require(principal, 'task.' + action)
        try:
            task = self._manager.get(task_id)
        except KeyError:
            self._deny(principal.id, "transition_denied")
        if action in ("approve", "reject"):
            if principal.kind != "human" or principal.id not in self._approvers or principal.id in (task.sender, task.recipient):
                self._deny(principal.id, "approval_denied")
            return self._manager.transition(task_id, task.sender, action, approved_by=principal.id)
        if principal.kind != "agent" or principal.id != task.recipient:
            self._deny(principal.id, "transition_denied")
        try:
            return self._manager.transition(task_id, principal.id, action)
        except PermissionError:
            self._deny(principal.id, "transition_denied")
