"""Explicit human-reviewed experience/decision journal.

Agent proposals are untrusted data, not instructions. An independently
retained evidence revision must support publication; changing that revision
suspends visibility. No automatic memory write, inference or context injection.
"""
from .evidence_ledger import (_canonical, _sha, _digest, _checked_body, _identifier,
                              _ID, _SHA, _now, _text)

_KINDS = ("experience", "decision")
_SCOPES = ("personal", "shared")
_DECISIONS = ("publish", "reject", "needs_revision", "revoke")
_STATES = {"pending":"pending", "publish":"published", "reject":"rejected",
           "needs_revision":"needs_revision", "revoke":"revoked"}
_MAX_REVIEWS = 16
_MAX_PAGE = 25
_MAX_PROPOSALS_PER_TASK_AUTHOR = 8
_COLUMNS = "seq,proposal_id,request_sha,author,scope,task_id,body,review_count,review_head,last_decision"


def _page(limit, before):
    if type(limit) is not int or not 1 <= limit <= _MAX_PAGE:
        raise ValueError("Invalid learning page size")
    if before is not None and (type(before) is not int or not 1 <= before <= 2**63-1):
        raise ValueError("Invalid learning cursor")


def _fields(kind, scope, title, content, rationale, limitations):
    if not isinstance(kind,str) or kind not in _KINDS or not isinstance(scope,str) or scope not in _SCOPES:
        raise ValueError("Invalid kind or scope")
    if not isinstance(limitations,list) or not 1 <= len(limitations) <= 8:
        raise ValueError("One to eight limitations required")
    for item in limitations:
        _text(item,256)
    return {"kind":kind,"scope":scope,"title":_text(title,128),
            "content":_text(content,2048),"rationale":_text(rationale,1024),
            "limitations":list(limitations)}


class LearningJournal:
    """Host-only facade; shares transactions with the task/evidence ledger."""

    def __init__(self, ledger, gateway):
        self.ledger = ledger
        self.gateway = gateway
        self.org = gateway._manager.organization
        with ledger._db() as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS learning_proposals (
                seq INTEGER PRIMARY KEY, proposal_id TEXT NOT NULL UNIQUE,
                request_sha TEXT NOT NULL UNIQUE, author TEXT NOT NULL, scope TEXT NOT NULL,
                task_id TEXT NOT NULL, body TEXT NOT NULL, review_count INTEGER NOT NULL DEFAULT 0,
                review_head TEXT NOT NULL, last_decision TEXT NOT NULL DEFAULT 'pending')""")
            db.execute("""CREATE TABLE IF NOT EXISTS learning_reviews (
                proposal_id TEXT NOT NULL, revision INTEGER NOT NULL,
                digest TEXT NOT NULL UNIQUE, body TEXT NOT NULL,
                PRIMARY KEY(proposal_id,revision),
                FOREIGN KEY(proposal_id) REFERENCES learning_proposals(proposal_id))""")
            db.execute("CREATE INDEX IF NOT EXISTS learning_author_seq ON learning_proposals(author,seq)")
            db.execute("CREATE INDEX IF NOT EXISTS learning_state_seq ON learning_proposals(last_decision,seq)")
            db.execute("CREATE INDEX IF NOT EXISTS learning_task_author ON learning_proposals(task_id,author)")

    def _reader(self, token, operation="learning.read", *, agent_only=False, human_only=False):
        p = self.gateway._authenticate(token)
        self.gateway._require(p,"learning.read")
        self.gateway._require(p,"task.read")
        self.gateway._require(p,operation)
        if p.kind=="agent" and not human_only:
            agent=self.org.agents.get(p.id)
            if agent is not None and {"learning.read",operation} <= agent.permissions:
                return p
        if p.kind=="human" and not agent_only and p.id in self.gateway._approvers:
            return p
        self.gateway._deny(p.id,"learning_access_denied")

    @staticmethod
    def _lookup(db, proposal_id):
        row=db.execute("SELECT "+_COLUMNS+" FROM learning_proposals WHERE proposal_id=?",(proposal_id,)).fetchone()
        if row is None:
            raise RuntimeError("Learning proposal unavailable")
        return row

    def _decode(self, db, row):
        seq,pid,request_sha,author,scope,task_id,raw,count,head,last=row
        proposal=_checked_body(raw,pid)
        base={k:v for k,v in proposal.items() if k!="created_utc"}
        if (proposal.get("schema")!=1 or proposal.get("author")!=author or author not in self.org.agents
                or proposal.get("scope")!=scope or scope not in _SCOPES
                or proposal.get("task",{}).get("task_id")!=task_id or _digest(base)!=request_sha
                or type(count) is not int or not 0<=count<=_MAX_REVIEWS):
            raise ValueError("Learning proposal link mismatch")
        if author not in (proposal["task"]["sender"],proposal["task"]["recipient"]):
            raise ValueError("Learning task participation mismatch")
        _identifier(head,_SHA)
        rows=db.execute("SELECT revision,digest,body FROM learning_reviews WHERE proposal_id=? ORDER BY revision LIMIT ?",
                        (pid,_MAX_REVIEWS+1)).fetchall()
        if len(rows)!=count:
            raise ValueError("Learning review history mismatch")
        previous=pid
        decision="pending"
        reviews=[]
        for i,(rev,digest,body) in enumerate(rows,1):
            review=_checked_body(body,digest)
            if (rev!=i or review.get("revision")!=i or review.get("schema")!=1
                    or review.get("proposal_id")!=pid or review.get("previous_sha256")!=previous
                    or review.get("actor") not in self.gateway._approvers or review.get("decision") not in _DECISIONS):
                raise ValueError("Learning review chain mismatch")
            decision=review["decision"]
            if decision=="publish":
                _identifier(review.get("evidence_id"),_SHA)
                _identifier(review.get("evidence_head"),_SHA)
            elif review.get("evidence_id") is not None or review.get("evidence_head") is not None:
                raise ValueError("Unexpected evidence association")
            reviews.append({"sha256":digest,**review})
            previous=digest
        if previous!=head or decision!=last:
            raise ValueError("Learning review head mismatch")
        return {"proposal_id":pid,"proposal":proposal,"reviews":reviews,
                "review_count":count,"review_head":head,"decision":decision}

    def _linked_task(self, db, proposal):
        _,snapshot=self.ledger._task_snapshot(db,proposal["task"]["task_id"])
        if snapshot!=proposal["task"]:
            raise ValueError("Learning task snapshot mismatch")

    def _evidence(self, db, proposal, record_id, expected_head):
        value=self.ledger._read_row(db,self.ledger._lookup(db,record_id),check_task=True)
        if (value["record"]["task"]!=proposal["task"] or value["decision"]!="retain_reference"
                or value["review_head"]!=expected_head):
            raise RuntimeError("Retained matching evidence revision required")
        return value

    def _effective(self, db, value):
        state=_STATES[value["decision"]]
        if state=="published":
            review=value["reviews"][-1]
            try:
                self._evidence(db,value["proposal"],review["evidence_id"],review["evidence_head"])
            except (ValueError,RuntimeError):
                # Missing/changed/corrupted evidence never silently reactivates a publication.
                state="suspended"
        return state

    def _candidate(self, db, proposal):
        """Only called after reviewer evidence-read authorization."""
        row=db.execute("SELECT record_id FROM evidence_records WHERE task_id=?",
                       (proposal["task"]["task_id"],)).fetchone()
        if row is None:
            return None
        try:
            value=self.ledger._read_row(db,self.ledger._lookup(db,row[0]),check_task=True)
            if value["record"]["task"]!=proposal["task"]:
                return None
            return {"record_id":value["record_id"],"review_head":value["review_head"],"decision":value["decision"]}
        except (ValueError,RuntimeError):
            return None

    def _view(self, db, value, principal):
        state=self._effective(db,value)
        common={"proposal_id":value["proposal_id"],"state":state,
                "claims_verified":False,"automatic_context_injection":False}
        proposal=value["proposal"]
        if principal.kind=="human":
            # Candidate metadata is separately gated; no source body/reviewer evidence notes returned.
            candidate=None
            if "evidence.read" in self.gateway._policy.operations(principal):
                candidate=self._candidate(db,proposal)
            return {**value,**common,"candidate_evidence":candidate}
        # Only the proposer may see the pending proposal or its private task reference.
        if proposal["author"]!=principal.id:
            raise PermissionError("Learning proposal scope mismatch")
        return {**common,"proposal":{k:proposal[k] for k in
                    ("kind","scope","title","content","rationale","limitations","created_utc")},
                "task_id":proposal["task"]["task_id"],"review_count":value["review_count"]}
        # Review notes, evidence IDs and heads remain reviewer-only.

    def propose(self, token, task_id, kind, scope, title, content, rationale, limitations):
        p=self._reader(token,"learning.propose",agent_only=True)
        _identifier(task_id,_ID)
        fields=_fields(kind,scope,title,content,rationale,limitations)
        # Check participant access before inspecting completed-task contents or lifecycle.
        self.gateway.get(token,task_id)
        with self.ledger._db() as db,db:
            db.execute("BEGIN IMMEDIATE")
            task,snapshot=self.ledger._task_snapshot(db,task_id)
            if p.id not in (task.sender,task.recipient):
                # No unauthorized access, even if task changed since gateway check.
                raise PermissionError("Learning task participation denied")
            base={"schema":1,"author":p.id,"task":snapshot,**fields}
            request_sha=_digest(base)
            row=db.execute("SELECT "+_COLUMNS+" FROM learning_proposals WHERE request_sha=?",(request_sha,)).fetchone()
            if row is not None:
                return self._view(db,self._decode(db,row),p)
            if db.execute("SELECT COUNT(*) FROM learning_proposals WHERE task_id=? AND author=?",
                          (task_id,p.id)).fetchone()[0]>=_MAX_PROPOSALS_PER_TASK_AUTHOR:
                raise RuntimeError("Learning proposals per task limit reached")
            body=_canonical({**base,"created_utc":_now()})
            pid=_sha(body)
            db.execute("""INSERT INTO learning_proposals(proposal_id,request_sha,author,scope,task_id,body,review_head)
                        VALUES (?,?,?,?,?,?,?)""",(pid,request_sha,p.id,scope,task_id,body,pid))
            return self._view(db,self._decode(db,self._lookup(db,pid)),p)

    def read(self, token, proposal_id):
        p=self._reader(token)
        _identifier(proposal_id,_SHA)
        with self.ledger._db() as db,db:
            db.execute("BEGIN")
            # Scope the query, so unknown and unrelated identifiers have the same response.
            if p.kind=="agent":
                row=db.execute("SELECT "+_COLUMNS+" FROM learning_proposals WHERE proposal_id=? AND author=?",
                               (proposal_id,p.id)).fetchone()
                if row is None:
                    raise PermissionError("Learning proposal unavailable")
            else:
                row=self._lookup(db,proposal_id)
            return self._view(db,self._decode(db,row),p)

    def _rows(self, db, p, limit, before, *, journal=False):
        where=[]
        params=[]
        if journal:
            where.extend(["last_decision='publish'","(scope='shared' OR author=?)"])
            params.append(p.id)
        elif p.kind=="agent":
            where.append("author=?")
            params.append(p.id)
        if before is not None:
            where.append("seq<?")
            params.append(before)
        sql="SELECT "+_COLUMNS+" FROM learning_proposals"
        if where:
            sql+=" WHERE "+" AND ".join(where)
        return db.execute(sql+" ORDER BY seq DESC LIMIT ?",(*params,limit+1)).fetchall()

    def proposals(self, token, limit=25, before=None):
        p=self._reader(token)
        _page(limit,before)
        with self.ledger._db() as db,db:
            db.execute("BEGIN")
            rows=self._rows(db,p,limit,before)
            items=[]
            for row in rows[:limit]:
                value=self._decode(db,row)
                prop=value["proposal"]
                if p.kind=="agent" and prop["author"]!=p.id:
                    raise PermissionError("Learning proposal scope mismatch")
                item={"proposal_id":value["proposal_id"],"kind":prop["kind"],"scope":prop["scope"],
                      "title":prop["title"],"state":self._effective(db,value),"task_id":prop["task"]["task_id"]}
                if p.kind=="human":
                    item["author"]=prop["author"]
                items.append(item)
            return {"proposals":items,"next_before":rows[limit-1][0] if len(rows)>limit else None}

    def journal(self, token, limit=25, before=None):
        p=self._reader(token,agent_only=True)
        _page(limit,before)
        with self.ledger._db() as db,db:
            db.execute("BEGIN")
            rows=self._rows(db,p,limit,before,journal=True)
            items=[]
            for row in rows[:limit]:
                value=self._decode(db,row)
                prop=value["proposal"]
                if prop["scope"]!="shared" and prop["author"]!=p.id:
                    raise PermissionError("Learning journal scope mismatch")
                if self._effective(db,value)!="published":
                    continue
                # Deliberately omit task/author/evidence identifiers and all reviewer notes.
                items.append({"entry_id":value["proposal_id"],**{k:prop[k] for k in
                              ("kind","scope","title","content","rationale","limitations")},
                              "claims_verified":False})
            # Cursor refers to scanned candidates, even when suspended entries were omitted.
            return {"entries":items,"next_before":rows[limit-1][0] if len(rows)>limit else None,
                    "claims_verified":False,"automatic_context_injection":False}

    def review(self, token, proposal_id, expected_head, decision, note, evidence_id, evidence_head):
        p=self._reader(token,"learning.review",human_only=True)
        _identifier(proposal_id,_SHA)
        _identifier(expected_head,_SHA)
        _text(note,1024)
        if not isinstance(decision,str) or decision not in _DECISIONS:
            raise ValueError("Invalid learning decision")
        if decision=="publish":
            self.gateway._require(p,"learning.publish")
            self.gateway._require(p,"evidence.read")
            _identifier(evidence_id,_SHA)
            _identifier(evidence_head,_SHA)
        elif evidence_id is not None or evidence_head is not None:
            raise ValueError("Evidence association only for publication")
        with self.ledger._db() as db,db:
            db.execute("BEGIN IMMEDIATE")
            value=self._decode(db,self._lookup(db,proposal_id))
            prop=value["proposal"]
            if value["review_head"]!=expected_head:
                raise RuntimeError("Learning revision conflict")
            revision=value["review_count"]+1
            if revision>_MAX_REVIEWS or (revision==_MAX_REVIEWS and decision=="publish"):
                raise RuntimeError("Learning review limit; final slot reserved against unrevokeable publication")
            if decision=="revoke" and value["decision"]!="publish":
                raise ValueError("No publication to revoke")
            if decision=="publish":
                if prop["scope"]=="shared":
                    # Inside the write transaction: check policy directly rather than opening
                    # a second SQLite connection to log a denial while holding the write lock.
                    self.gateway._policy.require(p,"learning.publish_shared")
                self._linked_task(db,prop)
                self._evidence(db,prop,evidence_id,evidence_head)
            body={"schema":1,"proposal_id":proposal_id,"revision":revision,"previous_sha256":expected_head,
                  "actor":p.id,"created_utc":_now(),"decision":decision,"note":note,
                  "evidence_id":evidence_id,"evidence_head":evidence_head}
            raw=_canonical(body)
            digest=_sha(raw)
            db.execute("INSERT INTO learning_reviews VALUES (?,?,?,?)",(proposal_id,revision,digest,raw))
            db.execute("UPDATE learning_proposals SET review_count=?,review_head=?,last_decision=? WHERE proposal_id=?",
                       (revision,digest,decision,proposal_id))
            return self._view(db,self._decode(db,self._lookup(db,proposal_id)),p)
