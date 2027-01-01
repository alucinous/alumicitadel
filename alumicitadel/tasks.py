"""Task lifecycle with optional transactional persistence. Caller must authenticate actor IDs externally."""
from dataclasses import dataclass, replace
from collections import deque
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
    result: str | None = None
    parent_id: str | None = None

@dataclass(frozen=True)
class Event:
    task_id: str
    actor: str
    action: str

class TaskManager:
    def __init__(self, organization, audit_store=None, task_store=None):
        if audit_store is not None and task_store is not None:
            raise ValueError("Choose one audit backend")
        self.organization = organization
        self._task_store = task_store
        self._audit_store = audit_store
        self._tasks = {}
        # Persistent mode relies on SQLite; retain only a bounded recent cache.
        self._events = deque(maxlen=1000) if task_store is not None else []
        self._lock = RLock()

    def _record(self, event):
        if self._audit_store is not None:
            self._audit_store.append(event)
        if self._task_store is not None:
            self._task_store.append_event(event)
        self._events.append(event)

    def _save(self, task, event, revision=None, *, before_save=None):
        if self._task_store is not None:
            self._task_store.save(task, event, revision, before_save=before_save)
            self._events.append(event)
        else:
            if before_save is not None:
                raise RuntimeError("Start callback requires persistent storage")
            self._record(event)
            self._tasks[task.id] = task

    def get(self, task_id):
        with self._lock:
            if self._task_store is not None:
                return self._task_store.load(task_id)[0]
            return self._tasks[task_id]

    @property
    def events(self):
        with self._lock:
            return tuple(self._events)

    def submit(self, sender, recipient, permission, description, *, parent_id=None):
        with self._lock:
            if not self.organization.can_delegate(sender, recipient, permission):
                raise PermissionError("Delegation denied")
            if not isinstance(description, str) or not description.strip() or len(description) > 16384:
                raise ValueError("Description required")
            if parent_id is not None:
                if not isinstance(parent_id, str) or not parent_id or len(parent_id)>64:
                    raise ValueError("Invalid parent task")
                try:
                    parent = self.get(parent_id)
                except KeyError:
                    raise PermissionError("Delegation denied") from None
                if parent.recipient != sender or parent.state not in ("approved", "completed"):
                    raise PermissionError("Delegation denied")
            task = Task(uuid4().hex, sender, recipient, permission, description, parent_id=parent_id)
            self._save(task, Event(task.id, sender, "submitted"))
            return task

    def recover(self, task_id, human):
        """Trusted host must authenticate the human and own the execution lease."""
        with self._lock:
            if self._task_store is not None:
                task, revision = self._task_store.load(task_id)
            else:
                task, revision = self._tasks[task_id], None
            if task.state != "running" or not isinstance(human, str) or not human.strip() or human in (task.sender, task.recipient):
                raise PermissionError("Recovery denied")
            updated = replace(task, state="failed", result=None)
            self._save(updated, Event(task.id, human, "interrupted"), revision)
            return updated

    def list_tasks(self, actor=None, limit=100):
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Invalid list limit")
        with self._lock:
            if self._task_store is not None:
                return self._task_store.list_tasks(actor, limit)
            return tuple({"id":t.id,"sender":t.sender,"recipient":t.recipient,
                          "permission":t.permission,"state":t.state,"parent_id":t.parent_id}
                         for t in reversed(self._tasks.values())
                         if actor is None or actor in (t.sender,t.recipient))[:limit]

    def list_running(self,limit=100):
        if type(limit) is not int or not 1<=limit<=100:
            raise ValueError("Invalid list limit")
        with self._lock:
            if self._task_store is not None:
                return self._task_store.list_tasks(None,limit,running_only=True)
            return tuple({"id":t.id,"sender":t.sender,"recipient":t.recipient,
                          "permission":t.permission,"state":t.state,"parent_id":t.parent_id}
                         for t in self._tasks.values() if t.state=="running")[:limit]

    def transition(self, task_id, actor, action, *, approved_by=None, result=None, before_start=None):
        with self._lock:
            if self._task_store is not None:
                task, revision = self._task_store.load(task_id)
            else:
                task, revision = self._tasks[task_id], None
            rules = {
                ("pending", "approve"): (task.sender, "approved"),
                ("pending", "reject"): (task.sender, "rejected"),
                ("approved", "start"): (task.recipient, "running"),
                ("running", "complete"): (task.recipient, "completed"),
                ("running", "fail"): (task.recipient, "failed"),
            }
            if approved_by is not None and (action not in ('approve', 'reject') or not isinstance(approved_by, str) or not approved_by.strip() or approved_by in (task.sender, task.recipient)):
                raise PermissionError('Invalid independent approver')
            rule = rules.get((task.state, action))
            if rule is None or actor != rule[0]:
                self._record(Event(task.id, actor, "denied"))
                raise PermissionError("Transition denied")
            if action == "start" and not self.organization.can_delegate(
                task.sender, task.recipient, task.permission
            ):
                self._record(Event(task.id, actor, "denied"))
                raise PermissionError("Delegation denied")
            if result is not None and (action != "complete" or not isinstance(result, str) or len(result.encode("utf-8")) > 1048576):
                raise ValueError("Invalid result")
            if before_start is not None and action!="start":
                raise ValueError("Callback only allowed at start")
            updated = replace(task, state=rule[1], result=result)
            self._save(updated, Event(task.id, approved_by if approved_by is not None else actor, action), revision, before_save=before_start)
            return updated

