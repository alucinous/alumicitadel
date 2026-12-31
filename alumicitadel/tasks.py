"""In-memory task lifecycle. Caller must authenticate actor IDs externally."""
from dataclasses import dataclass, replace
from uuid import uuid4
from threading import RLock

@dataclass(frozen=True)
class Task:
    id: str
    sender: str
    recipient: str
    permission: str
    description: str
    state: str = "pending"

@dataclass(frozen=True)
class Event:
    task_id: str
    actor: str
    action: str

class TaskManager:
    def __init__(self, organization, audit_store=None):
        self.organization = organization
        self._audit_store = audit_store
        self._tasks = {}
        self._events = []
        self._lock = RLock()

    def _record(self, event):
        if self._audit_store is not None:
            self._audit_store.append(event)
        self._events.append(event)

    @property
    def events(self):
        with self._lock:
            return tuple(self._events)

    def submit(self, sender, recipient, permission, description):
        with self._lock:
            if not self.organization.can_delegate(sender, recipient, permission):
                raise PermissionError("Delegation denied")
            if not isinstance(description, str) or not description.strip():
                raise ValueError("Description required")
            task = Task(uuid4().hex, sender, recipient, permission, description)
            self._record(Event(task.id, sender, "submitted"))
            self._tasks[task.id] = task
            return task

    def transition(self, task_id, actor, action):
        with self._lock:
            task = self._tasks[task_id]
            rules = {
                ("pending", "approve"): (task.sender, "approved"),
                ("pending", "reject"): (task.sender, "rejected"),
                ("approved", "start"): (task.recipient, "running"),
                ("running", "complete"): (task.recipient, "completed"),
                ("running", "fail"): (task.recipient, "failed"),
            }
            rule = rules.get((task.state, action))
            if rule is None or actor != rule[0]:
                self._record(Event(task.id, actor, "denied"))
                raise PermissionError("Transition denied")
            if action == "start" and not self.organization.can_delegate(
                task.sender, task.recipient, task.permission
            ):
                self._record(Event(task.id, actor, "denied"))
                raise PermissionError("Delegation denied")
            updated = replace(task, state=rule[1])
            self._record(Event(task.id, actor, action))
            self._tasks[task.id] = updated
            return updated
