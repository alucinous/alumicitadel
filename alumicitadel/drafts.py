"""Revisioned organization drafts. Saving never changes the active runtime."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import re
import sqlite3
from .config import organization_data, parse_organization

_ID=re.compile(r"[A-Za-z0-9_-]{1,64}")

def validate_host_organization(org):
    if len(org.agents)>256:
        raise ValueError("Too many agents")
    for a in org.agents.values():
        if not _ID.fullmatch(a.id) or a.id=="reviewer" or len(a.role)>128:
            raise ValueError("Invalid or reserved agent identity")
        if len(a.permissions)>32 or any(len(p)>128 for p in a.permissions):
            raise ValueError("Too many or oversized permissions")
    return org

def bind_host_database(path, organization, *, profile_digest=None):
    """Prevent accidental identity reuse when starting a different organization."""
    data=organization_data(validate_host_organization(organization))
    data["agents"].sort(key=lambda a:a["id"])
    digest=hashlib.sha256(json.dumps(data,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    with closing(sqlite3.connect(str(path))) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM sqlite_master WHERE type IN ('trigger','view') LIMIT 1").fetchone():
            raise ValueError("Unexpected database schema objects")
        existing={row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "host_organization" not in existing and existing:
            raise ValueError("Use a new dedicated database for this organization")
        if "host_profile" in existing:
            bound=db.execute("SELECT fingerprint FROM host_profile WHERE id=1").fetchone()
            if profile_digest is None or bound != (profile_digest,):
                raise ValueError("Database requires its original runtime profile")
        elif profile_digest is not None and existing:
            raise ValueError("Use a new dedicated database for a runtime profile")
        if profile_digest is not None and "host_profile" not in existing:
            db.execute("CREATE TABLE host_profile (id INTEGER PRIMARY KEY CHECK(id=1), fingerprint TEXT NOT NULL)")
            db.execute("INSERT INTO host_profile VALUES (1,?)",(profile_digest,))
        db.execute("CREATE TABLE IF NOT EXISTS host_organization (id INTEGER PRIMARY KEY CHECK(id=1), fingerprint TEXT NOT NULL)")
        db.execute("INSERT OR IGNORE INTO host_organization VALUES (1,?)",(digest,))
        if db.execute("SELECT fingerprint FROM host_organization WHERE id=1").fetchone()[0]!=digest:
            raise ValueError("Database belongs to a different organization; use a new database")

class OrganizationDrafts:
    def __init__(self,path,organization):
        self._path=str(path)
        original=json.dumps(organization_data(validate_host_organization(organization)),ensure_ascii=True)
        with closing(sqlite3.connect(self._path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS organization_drafts (id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, body TEXT NOT NULL, actor TEXT, updated_utc TEXT)")
            db.execute("INSERT OR IGNORE INTO organization_drafts VALUES (1,0,?,NULL,NULL)",(original,))
    def read(self):
        with closing(sqlite3.connect(self._path)) as db:
            revision,body,actor,updated=db.execute("SELECT revision,body,actor,updated_utc FROM organization_drafts WHERE id=1").fetchone()
        return {"revision":revision,"organization":json.loads(body),"updated_by":actor,"updated_utc":updated}
    def save(self,revision,data,actor):
        if type(revision) is not int or revision<0:
            raise ValueError("Invalid draft revision")
        org=validate_host_organization(parse_organization(data))
        normalized=organization_data(org)
        body=json.dumps(normalized,ensure_ascii=True)
        if len(body.encode())>60000:
            raise ValueError("Draft too large for dashboard")
        stamp=datetime.now(timezone.utc).isoformat()
        with closing(sqlite3.connect(self._path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("UPDATE organization_drafts SET revision=revision+1,body=?,actor=?,updated_utc=? WHERE id=1 AND revision=?",(body,actor,stamp,revision)).rowcount!=1:
                raise RuntimeError("Draft revision conflict; reload before editing")
        return {"revision":revision+1,"organization":normalized,"updated_by":actor,"updated_utc":stamp}
