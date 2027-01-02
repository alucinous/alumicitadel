"""Trusted host composition; not an operating-system sandbox."""
import hashlib
from .auth import Principal, Sessions
from .audit import AuditStore
from .budget import BudgetLedger
from .durable_mail import DurableMailbox
from .drafts import OrganizationDrafts
from .execution import Executor
from .evidence_ledger import EvidenceLedger
from .gateway import TaskGateway
from .leases import ExecutionLeases
from .learning import LearningJournal
from .learning_use import LearningUse
from .performance import Performance
from .memory import Memory
from .monitor import ResourceMonitor
from .policy import Policy
from .planning import Planning
from .presets import catalog
from .config import parse_organization
from .profile import make_profile
from .provisioning import Provisioner
from .router import ModelRouter
from .semantic import SemanticRetriever
from .skills import SkillRegistry
from .tasks import TaskManager
from .task_store import TaskStore

class SecureRuntime:
    """Host-only object. Expose only authenticated operations to clients."""
    def __init__(self, organization, database, grants, human_ids, *,
                 models=None, assignments=None, budget=8192, skills=None, draft_editor=False, agent_limits=None, task_routes=None, min_available_ram_mib=None, semantic_embedder=None):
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
        if task_routes:
            if models is None or any(agent not in organization.agents or
                not isinstance(permission,str) or permission.startswith(("learning.","performance.")) or permission not in organization.agents[agent].permissions or
                not organization.can_delegate(organization.agents[agent].manager,agent,permission)
                for agent,permission in task_routes):
                raise ValueError("Task routing requires a delegable permission")
        if semantic_embedder is not None and (models is None or min_available_ram_mib is None):
            raise ValueError("Semantic memory requires managed local resource policy")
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
        self._router = None
        self._semantic = None
        self.planning = None
        self.evidence_ledger = None
        self.learning = None
        self.learning_use = None
        self.performance = None
        self._skills = skills
        self._skill_executors = frozenset(assignments or ())
        if models is not None:
            self.budget = BudgetLedger(database, budget, agent_limits=agent_limits)
            router = ModelRouter(models, assignments, budget, ledger=self.budget,task_routes=task_routes,min_available_ram_mib=min_available_ram_mib)
            self._router = router
            if semantic_embedder is not None:
                self._semantic = SemanticRetriever(semantic_embedder,router,self.budget)
            self.evidence_ledger = EvidenceLedger(self._task_store,self.gateway)
            self.learning = LearningJournal(self.evidence_ledger,self.gateway)
            self.learning_use = LearningUse(self.learning,executable_agents=assignments)
            self.performance = Performance(self.learning_use)
            self.executor = Executor(manager, self.gateway, sessions, router, skills=skills, leases=ExecutionLeases(database),learning_use=self.learning_use)
            self.planning = Planning(self._task_store,self.gateway,executable_agents=assignments,
                                     skill_names=skills.names if skills is not None else ())

    def skill_catalog(self, token):
        """Read-only, role-scoped discovery; does not confer execution grants."""
        principal = self.gateway._authenticate(token)
        self.gateway._require(principal, "skill.catalog")
        human = principal.kind == "human" and principal.id in self.gateway._approvers
        if principal.kind != "agent" and not human:
            self.gateway._deny(principal.id, "skill_catalog_denied")
        org = self.gateway._manager.organization
        policy = self.gateway._policy
        rows = []
        for name in self._skills.names if self._skills is not None else ():
            eligible = []
            for target in org.agents.values():
                if target.id not in self._skill_executors or not org.can_delegate(target.manager, target.id, name):
                    continue
                if not {"task.execute", name} <= set(policy.operations(Principal(target.id, "agent"))):
                    continue
                if "task.submit" not in policy.operations(Principal(target.manager, "agent")):
                    continue
                if human or target.id == principal.id or target.manager == principal.id:
                    eligible.append(target.id)
            if human or eligible:
                # Built-in metadata describes only callables selected by the host
                # through builtin_skills, not arbitrary registrations by name.
                rows.append({**self._skills.describe(name), "eligible_recipients":sorted(eligible)})
        return rows

    def semantic_search(self, token, query, limit, mode):
        return self.memory.semantic_search(token,query,limit,mode,retriever=self._semantic)

    def budget_status(self, token):
        principal = self.gateway._authenticate(token)
        self.gateway._require(principal, "budget.read")
        if principal.kind != "human" or principal.id not in self.gateway._approvers or self.budget is None:
            self.gateway._deny(principal.id, "budget_read_denied")
        return {"remaining":self.budget.remaining,"usage":self.budget.summary(),"agent_limits":self.budget.agent_status(),"recovery":self.budget.recovery_status()}

    def routing_status(self, token):
        self._human_operation(token,"budget.read")
        if self._router is None:
            raise RuntimeError("Managed routing disabled")
        return self._router.configuration()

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


    def compare_completed_tasks(self, token, first_task_id, second_task_id):
        """Reviewer compares independently approved results, never approves either."""
        self._human_operation(token,"history.read")
        if first_task_id == second_task_id:
            raise ValueError("Choose two distinct tasks")
        first=self.gateway.get(token,first_task_id)
        second=self.gateway.get(token,second_task_id)
        if (first.state!="completed" or second.state!="completed" or first.recipient==second.recipient
                or first.permission!=second.permission or first.description!=second.description
                or first.permission.startswith("skill.")
                or not isinstance(first.result,str) or not isinstance(second.result,str)):
            raise ValueError("Require completed matching inputs and distinct agents")
        # In managed execution, completion is reached only after independent
        # approval. Also require approval evidence, including legacy databases.
        for task in (first,second):
            trace=self._task_store.trace(task.id)
            if not any(event["action"]=="approve" and event["actor"] in self.gateway._approvers
                       for event in trace["events"]):
                raise ValueError("Independent approval evidence unavailable")
        def item(task):
            return {"task_id":task.id,"agent":task.recipient,
                    "result_sha256":hashlib.sha256(task.result.encode("utf-8")).hexdigest()}
        return {"first":item(first),"second":item(second),"exact_agreement":first.result==second.result,
                "requires_human_review":True,"claims_verified":False,
                "scope":"independent task results; agreement is not verification"}
