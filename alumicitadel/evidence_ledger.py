"""Reviewer-only local evidence references, linked to managed task snapshots.

Hashes detect inconsistent records, not malicious rewriting of an entire DB.
Nothing here verifies a claim, executes a task, fetches a source or writes memory.
"""
from contextlib import closing
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
import re
import sqlite3

from .evidence import verify_evidence, rank_sources
from .research import validate_report, validate_url
from .tasks import Task

_ID = re.compile(r"[a-f0-9]{32}", re.ASCII)
_SHA = re.compile(r"[a-f0-9]{64}", re.ASCII)
_DECISIONS = ("retain_reference", "exclude", "needs_review")
_MAX_REVIEWS = 16
_MAX_PAGE = 25


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _digest(value):
    return _sha(_canonical(value))


def _unique(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return value


def _constant(_):
    raise ValueError("Non-finite JSON value")


def _parse(text):
    return json.loads(text, object_pairs_hook=_unique, parse_constant=_constant)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _utc(value):
    if not isinstance(value, str) or datetime.fromisoformat(value).utcoffset() != timezone.utc.utcoffset(None):
        raise ValueError("Missing or invalid UTC lifecycle timestamp")
    return value


def _text(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value.encode("utf-8")) > limit:
        raise ValueError("Invalid evidence review text")
    return value


def _identifier(value, pattern):
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError("Invalid evidence identifier")
    return value


def _checked_body(raw, digest):
    """Require exact canonical storage, with a bounded metadata body."""
    if not isinstance(raw, str) or len(raw) > 262144 or _sha(raw) != digest:
        raise ValueError("Evidence integrity mismatch")
    value = _parse(raw)
    if not isinstance(value, dict) or _canonical(value) != raw:
        raise ValueError("Evidence canonical form mismatch")
    return value


def _source_manifest(task):
    # Only recognize explicitly typed task permissions. Never trust arbitrary
    # model JSON, and never fetch again to build a persistent record.
    if task.permission == "skill.fetch_source":
        validate_url(task.description)
        report = validate_report(_parse(task.result), task.description)
        return "source_capture_report", [{
            key: report[key] for key in ("origin", "captured_utc", "media_type",
                                         "raw_sha256", "text_sha256", "truncated")
        }]
    if task.permission in ("skill.verify_evidence", "skill.rank_sources"):
        fn = verify_evidence if task.permission == "skill.verify_evidence" else rank_sources
        report = _parse(task.result)
        # Compare against deterministic recomputation of the supplied input,
        # not merely a report-shaped output. No external authenticity check.
        if _canonical(report) != _canonical(_parse(fn(task.description))):
            raise ValueError("Stored source report does not match supplied input")
        kind = "literal_match_report" if task.permission == "skill.verify_evidence" else "source_ranking_report"
        return kind, report["sources"]
    return "task_result", []


class EvidenceLedger:
    """Authenticated facade sharing the task SQLite DB and its transactions."""

    def __init__(self, task_store, gateway):
        self.store = task_store
        self.gateway = gateway
        if not gateway._managed_execution:
            raise ValueError("Evidence requires managed task execution")
        with self._db() as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS evidence_records (
                seq INTEGER PRIMARY KEY, record_id TEXT NOT NULL UNIQUE,
                task_id TEXT NOT NULL UNIQUE, body TEXT NOT NULL,
                review_count INTEGER NOT NULL DEFAULT 0, review_head TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS evidence_reviews (
                record_id TEXT NOT NULL, revision INTEGER NOT NULL,
                digest TEXT NOT NULL UNIQUE, body TEXT NOT NULL,
                PRIMARY KEY(record_id, revision),
                FOREIGN KEY(record_id) REFERENCES evidence_records(record_id))""")

    def _db(self):
        db = sqlite3.connect(self.store.path)
        db.execute("PRAGMA foreign_keys=ON")
        return closing(db)

    def _reviewer(self, token, operation="evidence.read"):
        principal = self.gateway._authenticate(token)
        self.gateway._require(principal, "evidence.read")
        self.gateway._require(principal, "task.read")
        self.gateway._require(principal, operation)
        if principal.kind != "human" or principal.id not in self.gateway._approvers:
            self.gateway._deny(principal.id, "evidence_access_denied")
        return principal

    def _task_snapshot(self, db, task_id):
        row = db.execute("SELECT body,revision FROM tasks WHERE id=?", (task_id,)).fetchone()
        if row is None:
            raise RuntimeError("Task unavailable")
        task = Task(**_parse(row[0]))
        revision = row[1]
        if (task.id != task_id or task.state != "completed" or not isinstance(task.result, str)
                or not isinstance(task.description, str) or type(revision) is not int or revision < 3):
            raise ValueError("A completed managed task with a result is required")
        # Exactly one valid lifecycle, ignoring denied attempts. No inference
        # of approval from a task state alone and no reliance on a truncated trace.
        rows = db.execute("""SELECT seq,actor,action,created_utc FROM task_events
            WHERE task_id=? AND action!='denied' ORDER BY seq LIMIT 5""", (task_id,)).fetchall()
        if ([r[2] for r in rows] != ["submitted", "approve", "start", "complete"]
                or rows[0][1] != task.sender or rows[1][1] not in self.gateway._approvers
                or rows[1][1] in (task.sender, task.recipient)
                or rows[2][1] != task.recipient or rows[3][1] != task.recipient):
            raise ValueError("Independent task lifecycle evidence unavailable")
        lifecycle = [{"seq":seq, "actor":actor, "action":action, "created_utc":_utc(stamp)}
                     for seq,actor,action,stamp in rows]
        snapshot = {"task_id":task.id, "sender":task.sender, "recipient":task.recipient,
                    "permission":task.permission, "parent_id":task.parent_id,
                    "task_revision":revision, "task_sha256":_digest(asdict(task)),
                    "description_sha256":_sha(task.description), "result_sha256":_sha(task.result),
                    "lifecycle":lifecycle}
        return task, snapshot

    @staticmethod
    def _lookup(db, record_id):
        row = db.execute("""SELECT seq,record_id,task_id,body,review_count,review_head
            FROM evidence_records WHERE record_id=?""", (record_id,)).fetchone()
        if row is None:
            raise RuntimeError("Evidence record unavailable")
        return row

    def _read_row(self, db, row, *, check_task):
        seq, record_id, task_id, raw, count, head = row
        record = _checked_body(raw, record_id)
        if (record.get("schema") != 1 or record.get("task", {}).get("task_id") != task_id
                or type(count) is not int or not 0 <= count <= _MAX_REVIEWS):
            raise ValueError("Evidence record link mismatch")
        _identifier(head, _SHA)
        rows = db.execute("""SELECT revision,digest,body FROM evidence_reviews
            WHERE record_id=? ORDER BY revision LIMIT ?""", (record_id, _MAX_REVIEWS + 1)).fetchall()
        if len(rows) != count:
            raise ValueError("Evidence review history mismatch")
        previous = record_id
        decision = "unreviewed"
        reviews = []
        for expected, (revision,digest,body) in enumerate(rows, 1):
            review = _checked_body(body,digest)
            if (revision != expected or review.get("revision") != expected
                    or review.get("record_id") != record_id or review.get("previous_sha256") != previous
                    or review.get("decision") not in _DECISIONS or review.get("schema") != 1):
                raise ValueError("Evidence review chain mismatch")
            reviews.append({"sha256":digest, **review})
            previous = digest
            decision = review["decision"]
        if previous != head:
            raise ValueError("Evidence review head mismatch")
        if check_task:
            _, snapshot = self._task_snapshot(db,task_id)
            if snapshot != record["task"]:
                raise ValueError("Evidence task snapshot mismatch")
        return {"record_id":record_id, "record":record, "reviews":reviews,
                "review_head":head, "review_count":count, "decision":decision,
                "integrity_scope":"record_review_chain_and_task_link" if check_task else "record_and_review_chain_only",
                "claims_verified":False, "source_authenticity_verified":False}

    def register(self, token, task_id):
        principal = self._reviewer(token, "evidence.register")
        _identifier(task_id, _ID)
        with self._db() as db, db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute("""SELECT seq,record_id,task_id,body,review_count,review_head
                FROM evidence_records WHERE task_id=?""", (task_id,)).fetchone()
            if previous is not None:
                # Idempotent, but never silently return a broken record.
                return self._read_row(db,previous,check_task=True)
            task,snapshot = self._task_snapshot(db,task_id)
            kind,sources = _source_manifest(task)
            record = {"schema":1, "task":snapshot, "kind":kind, "sources":sources,
                      "registered_by":principal.id,"registered_utc":_now(),
                      "claims_verified":False, "source_authenticity_verified":False,
                      "limitations":["Task completion and hashes do not establish truth.",
                                     "Source descriptors are supplied or reported; no independent source validation.",
                                     "No task body, raw source text or result body copied into this record."]}
            body = _canonical(record)
            record_id = _sha(body)
            _checked_body(body,record_id)
            db.execute("""INSERT INTO evidence_records(record_id,task_id,body,review_head)
                VALUES (?,?,?,?)""", (record_id,task_id,body,record_id))
            return self._read_row(db,self._lookup(db,record_id),check_task=True)

    def read(self, token, record_id):
        self._reviewer(token)
        _identifier(record_id, _SHA)
        with self._db() as db, db:
            db.execute("BEGIN")
            return self._read_row(db,self._lookup(db,record_id),check_task=True)

    def list(self, token, limit=25, before=None):
        self._reviewer(token)
        if type(limit) is not int or not 1 <= limit <= _MAX_PAGE:
            raise ValueError("Invalid evidence page size")
        if before is not None and (type(before) is not int or not 1 <= before <= 2**63-1):
            raise ValueError("Invalid evidence cursor")
        with self._db() as db, db:
            db.execute("BEGIN")
            query = "SELECT seq,record_id,task_id,body,review_count,review_head FROM evidence_records"
            params = ()
            if before is not None:
                query += " WHERE seq<?"
                params = (before,)
            rows = db.execute(query+" ORDER BY seq DESC LIMIT ?", (*params,limit+1)).fetchall()
            items = []
            for row in rows[:limit]:
                value = self._read_row(db,row,check_task=False)
                rec = value["record"]
                items.append({"record_id":value["record_id"], "task_id":rec["task"]["task_id"],
                              "permission":rec["task"]["permission"],"recipient":rec["task"]["recipient"],
                              "kind":rec["kind"],"registered_utc":rec["registered_utc"],
                              "decision":value["decision"],"review_count":value["review_count"]})
            return {"records":items, "next_before":rows[limit-1][0] if len(rows)>limit else None,
                    "integrity_scope":"record_and_review_chain_only", "claims_verified":False}

    def review(self, token, record_id, expected_head, decision, note, open_questions):
        principal = self._reviewer(token,"evidence.review")
        _identifier(record_id,_SHA)
        _identifier(expected_head,_SHA)
        if not isinstance(decision,str) or decision not in _DECISIONS:
            raise ValueError("Invalid evidence decision")
        _text(note,1024)
        if not isinstance(open_questions,list) or len(open_questions)>8:
            raise ValueError("Too many open questions")
        for question in open_questions:
            _text(question,256)
        with self._db() as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = self._lookup(db,record_id)
            current = self._read_row(db,row,check_task=True)
            if current["review_head"] != expected_head:
                raise RuntimeError("Evidence revision conflict; reload before review")
            revision = current["review_count"] + 1
            if revision > _MAX_REVIEWS:
                raise RuntimeError("Evidence review history limit reached")
            body = {"schema":1,"record_id":record_id,"revision":revision,
                    "previous_sha256":expected_head,"actor":principal.id,"created_utc":_now(),
                    "decision":decision,"note":note,"open_questions":list(open_questions)}
            raw = _canonical(body)
            digest = _sha(raw)
            db.execute("INSERT INTO evidence_reviews VALUES (?,?,?,?)",(record_id,revision,digest,raw))
            db.execute("UPDATE evidence_records SET review_count=?,review_head=? WHERE record_id=?",
                       (revision,digest,record_id))
            return self._read_row(db,self._lookup(db,record_id),check_task=True)
