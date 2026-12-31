"""Trusted host composition; not an operating-system sandbox."""
from .auth import Sessions
from .audit import AuditStore
from .budget import BudgetLedger
from .durable_mail import DurableMailbox
from .execution import Executor
from .gateway import TaskGateway
from .leases import ExecutionLeases
from .memory import Memory
from .policy import Policy
from .provisioning import Provisioner
from .router import ModelRouter
from .skills import SkillRegistry
from .tasks import TaskManager
from .task_store import TaskStore

class SecureRuntime:
    """Host-only object. Expose only authenticated operations to clients."""
    def __init__(self, organization, database, grants, human_ids, *,
                 models=None, assignments=None, budget=8192, skills=None):
        if grants is None:
            raise ValueError("Explicit grants required")
        if (models is None) != (assignments is None):
            raise ValueError("Models and assignments must be configured together")
        if skills is not None and (models is None or not isinstance(skills, SkillRegistry)):
            raise ValueError("Skills require managed execution and a trusted registry")
        if assignments is not None and any(agent not in organization.agents for agent in assignments):
            raise ValueError("Unknown agent assignment")
        humans = frozenset(human_ids)
        sessions = Sessions()
        policy = Policy(grants)
        self.provisioner = Provisioner(organization, sessions, humans)
        manager = TaskManager(organization, task_store=TaskStore(database))
        self.gateway = TaskGateway(manager, sessions, humans, security_audit=AuditStore(database),
                                   policy=policy, managed_execution=models is not None)
        self.mail = DurableMailbox(database, organization, sessions, policy=policy)
        self.memory = Memory(database, sessions, humans, organization, policy=policy)
        self.executor = None
        self.budget = None
        if models is not None:
            self.budget = BudgetLedger(database, budget)
            router = ModelRouter(models, assignments, budget, ledger=self.budget)
            self.executor = Executor(manager, self.gateway, sessions, router, skills=skills, leases=ExecutionLeases(database))

    def budget_status(self, token):
        principal = self.gateway._authenticate(token)
        self.gateway._require(principal, "budget.read")
        if principal.kind != "human" or principal.id not in self.gateway._approvers or self.budget is None:
            self.gateway._deny(principal.id, "budget_read_denied")
        return {"remaining":self.budget.remaining,"usage":self.budget.summary()}
