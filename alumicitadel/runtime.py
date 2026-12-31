"""Trusted host composition; not an operating-system sandbox."""
from .auth import Sessions
from .audit import AuditStore
from .gateway import TaskGateway
from .policy import Policy
from .provisioning import Provisioner
from .tasks import TaskManager
from .task_store import TaskStore

class SecureRuntime:
    """Host-only object. Expose only authenticated gateway operations to clients."""
    def __init__(self, organization, database, grants, human_ids):
        if grants is None:
            raise ValueError("Explicit grants required")
        humans = frozenset(human_ids)
        sessions = Sessions()
        self.provisioner = Provisioner(organization, sessions, humans)
        self.gateway = TaskGateway(
            TaskManager(organization, task_store=TaskStore(database)),
            sessions, humans, security_audit=AuditStore(database),
            policy=Policy(grants))
