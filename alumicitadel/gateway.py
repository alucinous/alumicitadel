"""Authenticated task facade. Internal objects must remain in a trusted process."""
from .tasks import Event

class TaskGateway:
    def __init__(self, manager, sessions, approvers, security_audit=None, policy=None, *, managed_execution=False):
        self._manager = manager
        self._sessions = sessions
        self._approvers = frozenset(approvers)
        self._security_audit = security_audit
        self._policy = policy
        self._managed_execution = managed_execution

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

    def submit(self, token, recipient, permission, description, *, parent_id=None):
        principal = self._authenticate(token)
        self._require(principal, "task.submit")
        if principal.kind != "agent" or (isinstance(permission,str) and permission.startswith(("learning.","performance."))):
            self._deny(principal.id, "submission_denied")
        try:
            return self._manager.submit(principal.id, recipient, permission, description, parent_id=parent_id)
        except PermissionError:
            self._deny(principal.id, "submission_denied")

    def get(self, token, task_id):
        principal = self._authenticate(token)
        self._require(principal, "task.read")
        task = self._get_for_actor(principal, task_id)
        if not ((principal.kind == "agent" and principal.id in (task.sender, task.recipient)) or
                (principal.kind == "human" and principal.id in self._approvers)):
            self._deny(principal.id, "task_read_denied")
        return task

    def describe_session(self, token):
        principal = self._authenticate(token)
        self._require(principal, "task.read")
        return {"id":principal.id,"kind":principal.kind,
                "operations":self._policy.operations(principal) if self._policy is not None else [],
                "expires_in_ms":self._sessions.remaining_ms(token)}

    def organization_summary(self, token):
        principal = self._authenticate(token)
        self._require(principal, "org.read")
        return [{"id":a.id,"role":a.role,"manager":a.manager}
                for a in self._manager.organization.agents.values()]

    def list_tasks(self, token, limit=100):
        principal = self._authenticate(token)
        self._require(principal, "task.read")
        if principal.kind == "human" and principal.id in self._approvers:
            return self._manager.list_tasks(limit=limit)
        if principal.kind == "agent" and principal.id in self._manager.organization.agents:
            return self._manager.list_tasks(principal.id, limit)
        self._deny(principal.id, "task_read_denied")

    def list_running(self,token,limit=100):
        principal=self._authenticate(token)
        self._require(principal,"task.recover")
        self._require(principal,"task.read")
        if principal.kind!="human" or principal.id not in self._approvers:
            self._deny(principal.id,"recovery_denied")
        return self._manager.list_running(limit)

    def _authorize_recovery(self, token, task_id):
        principal = self._authenticate(token)
        self._require(principal, "task.recover")
        if principal.kind != "human" or principal.id not in self._approvers:
            self._deny(principal.id, "recovery_denied")
        self._get_for_actor(principal, task_id)
        return principal

    def _get_for_actor(self, principal, task_id):
        try:
            return self._manager.get(task_id)
        except KeyError:
            self._deny(principal.id, "transition_denied")

    def _authorize_execution(self, token, task_id):
        principal = self._authenticate(token)
        self._require(principal, "task.execute")
        task = self._get_for_actor(principal, task_id)
        if principal.kind != "agent" or principal.id != task.recipient or task.permission.startswith(("learning.","performance.")):
            self._deny(principal.id, "execution_denied")
        if task.permission.startswith("skill."):
            self._require(principal, task.permission)
        return principal

    def _start_execution(self, token, task_id, *, before_start=None):
        principal = self._authorize_execution(token, task_id)
        return principal, self._manager.transition(task_id, principal.id, "start", before_start=before_start)

    def transition(self, token, task_id, action):
        principal = self._authenticate(token)
        if action not in ('approve', 'reject', 'start', 'complete', 'fail'):
            self._deny(principal.id, 'transition_denied')
        if self._managed_execution and action in ('start', 'complete', 'fail'):
            self._deny(principal.id, 'managed_execution_required')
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

