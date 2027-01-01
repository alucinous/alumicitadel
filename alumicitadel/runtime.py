"""Trusted host composition; not an operating-system sandbox."""
from .auth import Sessions
from .audit import AuditStore
from .budget import BudgetLedger
from .durable_mail import DurableMailbox
from .drafts import OrganizationDrafts
from .execution import Executor
from .gateway import TaskGateway
from .leases import ExecutionLeases
from .memory import Memory
from .monitor import ResourceMonitor
from .policy import Policy
from .presets import catalog
from .config import parse_organization
from .profile import make_profile
from .provisioning import Provisioner
from .router import ModelRouter
from .skills import SkillRegistry
from .tasks import TaskManager
from .task_store import TaskStore

class SecureRuntime:
    """Host-only object. Expose only authenticated operations to clients."""
    def __init__(self, organization, database, grants, human_ids, *,
                 models=None, assignments=None, budget=8192, skills=None, draft_editor=False, agent_limits=None):
        if grants is None:
            raise ValueError("Explicit grants required")
        if (models is None) != (assignments is None):
            raise ValueError("Models and assignments must be configured together")
        if skills is not None and (models is None or not isinstance(skills, SkillRegistry)):
            raise ValueError("Skills require managed execution and a trusted registry")
        if assignments is not None and any(agent not in organization.agents for agent in assignments):
            raise ValueError("Unknown agent assignment")
        if agent_limits and (assignments is None or any(a not in assignments for a in agent_limits)):
            raise ValueError("Agent budget requires an assigned model")
        humans = frozenset(human_ids)
        sessions = Sessions()
        policy = Policy(grants)
        self.provisioner = Provisioner(organization, sessions, humans)
        self._task_store=TaskStore(database)
        self._audit=AuditStore(database)
        manager = TaskManager(organization, task_store=self._task_store)
        self.gateway = TaskGateway(manager, sessions, humans, security_audit=self._audit,
                                   policy=policy, managed_execution=models is not None)
        self.mail = DurableMailbox(database, organization, sessions, policy=policy)
        self.memory = Memory(database, sessions, humans, organization, policy=policy)
        self._monitor=ResourceMonitor(database)
        self.drafts = OrganizationDrafts(database,organization) if draft_editor else None
        self.executor = None
        self.budget = None
        if models is not None:
            self.budget = BudgetLedger(database, budget, agent_limits=agent_limits)
            router = ModelRouter(models, assignments, budget, ledger=self.budget)
            self.executor = Executor(manager, self.gateway, sessions, router, skills=skills, leases=ExecutionLeases(database))

    def budget_status(self, token):
        principal = self.gateway._authenticate(token)
        self.gateway._require(principal, "budget.read")
        if principal.kind != "human" or principal.id not in self.gateway._approvers or self.budget is None:
            self.gateway._deny(principal.id, "budget_read_denied")
        return {"remaining":self.budget.remaining,"usage":self.budget.summary(),"agent_limits":self.budget.agent_status(),"recovery":self.budget.recovery_status()}

    def _human_operation(self, token, operation):
        principal = self.gateway._authenticate(token)
        self.gateway._require(principal, operation)
        if principal.kind != "human" or principal.id not in self.gateway._approvers:
            self.gateway._deny(principal.id,"human_operation_denied")
        return principal

    def organization_presets(self, token):
        self._human_operation(token,"org.edit")
        if self.drafts is None:
            raise RuntimeError("Draft editor disabled")
        return catalog()

    def read_draft(self, token):
        self._human_operation(token,"org.edit")
        if self.drafts is None:
            raise RuntimeError("Draft editor disabled")
        return self.drafts.read()

    def save_draft(self, token, revision, organization):
        principal=self._human_operation(token,"org.edit")
        if self.drafts is None:
            raise RuntimeError("Draft editor disabled")
        return self.drafts.save(revision,organization,principal.id)

    def preview_profile(self, token, revision, settings):
        self._human_operation(token,"org.edit")
        if self.drafts is None:
            raise RuntimeError("Draft editor disabled")
        draft=self.drafts.read()
        if type(revision) is not int or draft["revision"]!=revision:
            raise RuntimeError("Draft revision conflict; reload before validating")
        return make_profile(parse_organization(draft["organization"]), settings)

    def monitor_status(self, token):
        self._human_operation(token,"monitor.read")
        return self._monitor.snapshot()

    def resource_history(self, token):
        self._human_operation(token,"monitor.read")
        return self._monitor.history()

    def task_trace(self, token, task_id):
        """Reviewer-only metadata trace; no description, result or memory bodies."""
        self._human_operation(token, "history.read")
        task = self.gateway.get(token, task_id)
        return {"task_id": task.id, **self._task_store.trace(task.id)}

    def operational_history(self, token):
        self._human_operation(token,"history.read")
        return {"tasks":self._task_store.history(),
                "security":[dict(zip(("seq","created_utc","task_id","actor","action"),r))
                            for r in self._audit.read(100)]}
