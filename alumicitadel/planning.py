"""Bounded, persistent, human-reviewed plans. Model text is never executed."""
from contextlib import closing
from dataclasses import asdict
from datetime import datetime, timezone
import json
import re
import sqlite3
from uuid import uuid4

from .auth import Principal
from .tasks import Task, Event

MAX_STEPS = 8
MAX_CHOICES = 16
MAX_DESCRIPTION_BYTES = 1200
_ID = re.compile(r"[a-z][a-z0-9_-]{0,31}", re.ASCII)
_UUID = re.compile(r"[a-f0-9]{32}", re.ASCII)
_RESERVED = ("plan.", "task.", "org.", "memory.", "mail.", "budget.", "history.", "monitor.", "evidence.", "learning.", "performance.")


def _text(value, maximum):
    if (not isinstance(value, str) or not value.strip()
            or len(value.encode("utf-8")) > maximum):
        raise ValueError("Invalid or oversized plan text")
    return value


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate plan JSON key")
    return result


def _constant(_):
    raise ValueError("Invalid plan JSON constant")


def parse_proposal(text, pairs):
    data = json.loads(_text(text, 16384), object_pairs_hook=_unique, parse_constant=_constant)
    if not isinstance(data, dict) or set(data) != {"steps"}:
        raise ValueError("Expected a JSON object with steps only")
    steps=data["steps"]
    if not isinstance(steps,list) or not 1<=len(steps)<=3:
        raise ValueError("Expected one to three proposal steps")
    allowed={"A"+str(i):pair for i,pair in enumerate(pairs,1)}
    resolved=[]
    for item in steps:
        if not isinstance(item,dict) or set(item)!={"id","assignment","description","depends_on"}:
            raise ValueError("Invalid proposal step fields")
        alias=item["assignment"]
        if not isinstance(alias,str) or alias not in allowed:
            raise PermissionError("Unknown proposal assignment")
        recipient,permission=allowed[alias]
        resolved.append({"id":item["id"],"recipient":recipient,"permission":permission,
                         "description":item["description"],"depends_on":item["depends_on"]})
    return resolved


def validate_steps(steps, can_delegate, allowed_pairs=None):
    """Validate an immutable directed acyclic graph; no implicit delegation."""
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
        raise ValueError("Expected one to eight plan steps")
    normalized = []
    ids = set()
    for step in steps:
        if not isinstance(step, dict) or set(step) != {"id", "recipient", "permission", "description", "depends_on"}:
            raise ValueError("Invalid step fields")
        identifier = step["id"]
        if not isinstance(identifier, str) or not _ID.fullmatch(identifier) or identifier in ids:
            raise ValueError("Invalid or duplicate step ID")
        ids.add(identifier)
        recipient = _text(step["recipient"], 64)
        permission = _text(step["permission"], 128)
        if not can_delegate(recipient, permission) or (allowed_pairs is not None and (recipient, permission) not in allowed_pairs):
            raise PermissionError("Plan delegation denied")
        description = _text(step["description"], MAX_DESCRIPTION_BYTES)
        deps = step["depends_on"]
        if (not isinstance(deps, list) or len(deps) >= MAX_STEPS
                or any(not isinstance(d, str) or not _ID.fullmatch(d) for d in deps)
                or identifier in deps or len(set(deps)) != len(deps)):
            raise ValueError("Invalid dependencies")
        normalized.append({"id":identifier,"recipient":recipient,"permission":permission,
                           "description":description,"depends_on":list(deps)})
    if any(set(s["depends_on"]) - ids for s in normalized):
        raise ValueError("Unknown dependency")
    resolved = set()
    while len(resolved) < len(ids):
        ready = {s["id"] for s in normalized if s["id"] not in resolved and set(s["depends_on"]) <= resolved}
        if not ready:
            raise ValueError("Cyclic dependencies")
        resolved.update(ready)
    return normalized


class Planning:
    """Trusted host-only facade, sharing task/database transactions."""
    def __init__(self, task_store, gateway, *, executable_agents, skill_names):
        self.store = task_store
        self.gateway = gateway
        self.org = gateway._manager.organization
        self.executors = frozenset(executable_agents)
        self.skills = frozenset(skill_names)
        with self._db() as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS plans (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, objective TEXT NOT NULL,
                state TEXT NOT NULL, source_task_id TEXT UNIQUE, choices TEXT,
                steps TEXT NOT NULL, reviewer TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS plan_step_tasks (
                plan_id TEXT NOT NULL, step_id TEXT NOT NULL, task_id TEXT NOT NULL UNIQUE,
                PRIMARY KEY(plan_id,step_id))""")
            db.execute("""CREATE TABLE IF NOT EXISTS plan_events (
                seq INTEGER PRIMARY KEY, plan_id TEXT NOT NULL, actor TEXT NOT NULL,
                action TEXT NOT NULL, step_id TEXT, created_utc TEXT NOT NULL)""")
            db.execute("CREATE INDEX IF NOT EXISTS plan_owner ON plans(owner)")
            db.execute("CREATE INDEX IF NOT EXISTS plan_event_id ON plan_events(plan_id,seq)")

    def _db(self):
        return closing(sqlite3.connect(self.store.path))

    def _manager(self, token):
        p = self.gateway._authenticate(token)
        self.gateway._require(p, "plan.manage")
        self.gateway._require(p, "plan.read")
        self.gateway._require(p, "task.submit")
        if (p.kind != "agent" or p.id not in self.org.agents
                or "plan.manage" not in self.org.agents[p.id].permissions):
            self.gateway._deny(p.id, "plan_management_denied")
        return p

    def _reader(self, token):
        p = self.gateway._authenticate(token)
        self.gateway._require(p, "plan.read")
        if p.kind == "human" and p.id in self.gateway._approvers:
            return p
        return self._manager(token)

    def _reviewer(self, token):
        p = self._reader(token)
        self.gateway._require(p, "plan.review")
        if p.kind != "human" or p.id not in self.gateway._approvers:
            self.gateway._deny(p.id, "plan_review_denied")
        return p

    def _can_delegate(self, owner, recipient, permission):
        if (recipient not in self.executors or permission.startswith(_RESERVED)
                or not self.org.can_delegate(owner,recipient,permission)):
            return False
        operations = self.gateway._policy.operations(Principal(recipient,"agent"))
        if "task.execute" not in operations:
            return False
        return not permission.startswith("skill.") or (permission in self.skills and permission in operations)

    def _can_propose(self, owner, recipient):
        return (recipient in self.executors and self.org.can_delegate(owner, recipient, "plan.propose")
                and "task.execute" in self.gateway._policy.operations(Principal(recipient,"agent")))

    def options(self, token):
        p = self._manager(token)
        pairs = [{"recipient":a.id,"permission":permission}
                 for a in self.org.agents.values() if a.manager == p.id
                 for permission in sorted(a.permissions) if self._can_delegate(p.id,a.id,permission)]
        return {"choices":pairs[:256],"choices_truncated":len(pairs)>256,
                "planners":[a.id for a in self.org.agents.values() if self._can_propose(p.id,a.id)],
                "max_steps":MAX_STEPS,"max_choices":MAX_CHOICES}

    @staticmethod
    def _event(db, plan_id, actor, action, step_id=None):
        db.execute("INSERT INTO plan_events(plan_id,actor,action,step_id,created_utc) VALUES(?,?,?,?,?)",
                   (plan_id,actor,action,step_id,datetime.now(timezone.utc).isoformat()))

    def _load(self, db, plan_id, p):
        if not isinstance(plan_id,str) or not _UUID.fullmatch(plan_id):
            raise PermissionError("Plan access denied")
        row = db.execute("SELECT owner,objective,state,source_task_id,choices,steps,reviewer FROM plans WHERE id=?",
                         (plan_id,)).fetchone()
        if row is None or (p.kind!="human" and row[0]!=p.id):
            raise PermissionError("Plan access denied")
        return dict(zip(("owner","objective","state","source_task_id","choices","steps","reviewer"),row))

    @staticmethod
    def _approval(db, task, approvers):
        return any(actor in approvers and actor not in (task.sender,task.recipient)
                   for (actor,) in db.execute("SELECT actor FROM task_events WHERE task_id=? AND action='approve'",(task.id,)))

    @staticmethod
    def _task(db, task_id):
        row = db.execute("SELECT body FROM tasks WHERE id=?", (task_id,)).fetchone()
        if row is None:
            raise RuntimeError("Linked task unavailable")
        task=Task(**json.loads(row[0]))
        if task.id!=task_id:
            raise RuntimeError("Linked task identity mismatch")
        return task

    def _validated(self, owner, steps, allowed=None):
        return validate_steps(steps,lambda recipient,permission:self._can_delegate(owner,recipient,permission),allowed)

    def create(self, token, objective, steps):
        p = self._manager(token)
        objective = _text(objective,512)
        steps = self._validated(p.id,steps)
        plan_id = uuid4().hex
        with self._db() as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO plans VALUES(?,?,?,'pending',NULL,NULL,?,NULL)",
                       (plan_id,p.id,objective,json.dumps(steps)))
            self._event(db,plan_id,p.id,"submitted")
        return self.read(token,plan_id)

    def request(self, token, objective, planner, choices):
        """Create an ordinary PENDING planning task and reserve its plan identity atomically."""
        p = self._manager(token)
        objective = _text(objective,512)
        if not isinstance(planner,str) or not self._can_propose(p.id,planner):
            self.gateway._deny(p.id,"plan_proposal_denied")
        if not isinstance(choices,list) or not 1<=len(choices)<=MAX_CHOICES:
            raise ValueError("Choose one to sixteen allowed assignments")
        pairs=[]
        for item in choices:
            if not isinstance(item,dict) or set(item)!={"recipient","permission"}:
                raise ValueError("Invalid assignment")
            pair=(_text(item["recipient"],64),_text(item["permission"],128))
            if pair in pairs or not self._can_delegate(p.id,*pair):
                raise PermissionError("Plan assignment denied")
            pairs.append(pair)
        # No hidden memory, results, prompts, or tools. Low-memory profiles use
        # the same 1200-byte input limit. Objective is untrusted data in JSON.
        prompt=("Propose a supervised plan, not an execution. Return ONLY JSON "
                '{"steps":[{"id":"a","assignment":"A1","description":"short task","depends_on":[]}]}. '
                "Use 1-3 steps with unique lowercase IDs. depends_on lists earlier step IDs. "
                "Select assignment IDs from the mapping; do NOT output recipient or permission fields. "
                "Use the objective to choose assignments and dependencies. No commands or extra keys. "
                "Input: "+json.dumps({"objective":objective,
                    "assignments":{"A"+str(i):{"recipient":r,"permission":p} for i,(r,p) in enumerate(pairs,1)}},
                    ensure_ascii=False,separators=(",",":")))
        _text(prompt,MAX_DESCRIPTION_BYTES)
        task=Task(uuid4().hex,p.id,planner,"plan.propose",prompt)
        plan_id=uuid4().hex
        with self._db() as db, db:
            db.execute("BEGIN IMMEDIATE")
            self.store.insert_new(db,task,Event(task.id,p.id,"submitted"))
            db.execute("INSERT INTO plans VALUES(?,?,?,'drafting',?,?,'[]',NULL)",
                       (plan_id,p.id,objective,task.id,json.dumps(pairs)))
            self._event(db,plan_id,p.id,"proposal_requested")
        return self.read(token,plan_id)

    def import_proposal(self, token, plan_id):
        p=self._manager(token)
        with self._db() as db, db:
            db.execute("BEGIN IMMEDIATE")
            plan=self._load(db,plan_id,p)
            if plan["state"]!="drafting" or not plan["source_task_id"]:
                raise RuntimeError("Plan proposal is not awaiting import")
            task=self._task(db,plan["source_task_id"])
            if (task.sender!=p.id or task.permission!="plan.propose"
                    or not self._can_propose(p.id,task.recipient) or task.state!="completed"
                    or not self._approval(db,task,self.gateway._approvers)):
                raise RuntimeError("Completed independently approved planning task required")
            pairs=[tuple(pair) for pair in json.loads(plan["choices"])]
            steps=self._validated(p.id,parse_proposal(task.result,pairs),set(pairs))
            # The model does not get an opportunity to expand its allowed scope.
            if len(steps)>3:
                raise ValueError("Model proposals are limited to three steps")
            db.execute("UPDATE plans SET state='pending',steps=? WHERE id=?",(json.dumps(steps),plan_id))
            self._event(db,plan_id,p.id,"proposal_imported")
        return self.read(token,plan_id)

    def discard(self, token, plan_id):
        """Close an unimported draft. The independent source task is not cancelled."""
        p=self._manager(token)
        with self._db() as db, db:
            db.execute("BEGIN IMMEDIATE")
            plan=self._load(db,plan_id,p)
            if plan["state"]!="drafting":
                raise RuntimeError("Only unimported proposals may be discarded")
            db.execute("UPDATE plans SET state='discarded' WHERE id=?",(plan_id,))
            self._event(db,plan_id,p.id,"discarded")
        return self.read(token,plan_id)

    def review(self, token, plan_id, action):
        p=self._reviewer(token)
        if action not in ("approve","reject"):
            raise ValueError("Invalid plan review action")
        with self._db() as db, db:
            db.execute("BEGIN IMMEDIATE")
            plan=self._load(db,plan_id,p)
            if plan["state"]!="pending" or p.id==plan["owner"]:
                raise RuntimeError("Independent pending plan review required")
            if action=="approve":
                self._validated(plan["owner"],json.loads(plan["steps"]))
            db.execute("UPDATE plans SET state=?,reviewer=? WHERE id=?",
                       ("approved" if action=="approve" else "rejected",p.id,plan_id))
            self._event(db,plan_id,p.id,action)
        return self.read(token,plan_id)

    def submit_step(self, token, plan_id, step_id):
        """Create exactly one ordinary pending task, only after prerequisites complete."""
        p=self._manager(token)
        if not isinstance(step_id,str) or not _ID.fullmatch(step_id):
            raise ValueError("Invalid step")
        with self._db() as db, db:
            db.execute("BEGIN IMMEDIATE")
            plan=self._load(db,plan_id,p)
            if plan["state"]!="approved" or plan["reviewer"] not in self.gateway._approvers or plan["reviewer"]==p.id:
                raise RuntimeError("Independent plan approval required")
            steps={step["id"]:step for step in self._validated(p.id,json.loads(plan["steps"]))}
            if step_id not in steps:
                raise ValueError("Unknown step")
            existing=dict(db.execute("SELECT step_id,task_id FROM plan_step_tasks WHERE plan_id=?",(plan_id,)))
            if step_id in existing:
                raise RuntimeError("Step already submitted")
            step=steps[step_id]
            for dep in step["depends_on"]:
                if dep not in existing:
                    raise RuntimeError("Dependency not completed")
                task=self._task(db,existing[dep])
                if task.state!="completed" or not self._approval(db,task,self.gateway._approvers):
                    raise RuntimeError("Dependency not independently approved and completed")
            task=Task(uuid4().hex,p.id,step["recipient"],step["permission"],step["description"])
            self.store.insert_new(db,task,Event(task.id,p.id,"submitted"))
            db.execute("INSERT INTO plan_step_tasks VALUES(?,?,?)",(plan_id,step_id,task.id))
            self._event(db,plan_id,p.id,"step_submitted",step_id)
        return asdict(task)

    def read(self, token, plan_id):
        p=self._reader(token)
        with self._db() as db, db:
            db.execute("BEGIN")
            plan=self._load(db,plan_id,p)
            steps=json.loads(plan["steps"])
            linked=dict(db.execute("SELECT step_id,task_id FROM plan_step_tasks WHERE plan_id=?",(plan_id,)))
            linked_tasks={s:self._task(db,t) for s,t in linked.items()}
            states={s:t.state for s,t in linked_tasks.items()}
            completed={s for s,t in linked_tasks.items() if t.state=="completed"
                       and self._approval(db,t,self.gateway._approvers)}
            for step in steps:
                i=step["id"]
                step["task_id"]=linked.get(i)
                step["state"]=states.get(i,"not_submitted")
                step["ready"]=(plan["state"]=="approved" and i not in linked
                               and set(step["depends_on"])<=completed)
            if plan["state"]=="approved":
                if steps and all(s["id"] in completed for s in steps):
                    progress="completed"
                elif any(s["state"] in ("failed","rejected") for s in steps):
                    progress="blocked"
                else:
                    progress="active"
            else:
                progress=plan["state"]
            events=[dict(zip(("actor","action","step_id","created_utc"),row))
                    for row in db.execute("SELECT actor,action,step_id,created_utc FROM plan_events WHERE plan_id=? ORDER BY seq DESC LIMIT 100",(plan_id,))]
            source=plan["source_task_id"]
            return {"id":plan_id,"owner":plan["owner"],"objective":plan["objective"],
                    "state":plan["state"],"progress":progress,"reviewer":plan["reviewer"],
                    "source_task_id":source,"source_state":self._task(db,source).state if source else None,
                    "steps":steps,"events":list(reversed(events)),"automatic_execution":False}

    def list(self, token):
        p=self._reader(token)
        sql="SELECT id,owner,state,source_task_id,substr(objective,1,120) FROM plans"
        args=()
        if p.kind!="human":
            sql+=" WHERE owner=?";args=(p.id,)
        with self._db() as db:
            rows=db.execute(sql+" ORDER BY rowid DESC LIMIT 100",args).fetchall()
        return [dict(zip(("id","owner","state","source_task_id","objective_preview"),row)) for row in rows]
